"""FastAPI backend for the QuickBasket customer assistant."""

import importlib
import os
import secrets
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from copilot.config import (
    get_embeddings,
    get_model,
    get_vector_client,
    store_today,
)
from copilot.customer_agent import (
    EXPECTED_DEPENDENCY_ERRORS,
    ExpectedDependencyError,
    build_customer_agent,
    chat_once,
    check_login,
    load_customers,
)
from copilot.knowledge import HelpSearch
from copilot.logs import log_event, redact_secrets
from copilot.store import Store

_WRONG_LOGIN_DETAIL = "Wrong customer ID or digits."
_RATE_WINDOW_SECONDS = 10 * 60.0
_DEFAULT_MAX_MESSAGES = 20
_MAX_FAILED_LOGINS = 5
_LOGIN_LOCK_SECONDS = 10 * 60.0
_RATE_LIMIT_DETAIL = (
    "Too many messages. Please wait a few minutes and try again."
)
_LOGIN_LOCKED_DETAIL = (
    "Too many failed login attempts. Please wait 10 minutes and try again."
)
_PUBLIC_TICKET_FIELDS = (
    "ticket_id",
    "status",
    "summary",
    "order_id",
    "staff_reply",
)
_TICKET_REPLY_SUFFIX = "Our team replies within 24 hours."
_TICKET_PRIORITIES = {
    "not_found": "normal",
    "asked_for_human": "normal",
    "refund_review": "high",
    "safety": "urgent",
    "legal": "high",
    "chat_flagged": "high",
    "tool_error": "normal",
}
_HANDOVER_SUMMARIES = {
    "asked_for_human": "Customer asked for a human",
    "safety": "Customer reported a safety concern",
    "legal": "Customer requested legal help",
}


class LoginRequest(BaseModel):
    """Login body accepting invalid field types so failures stay identical."""

    customer_id: Any = None
    last4: Any = None


class ChatRequest(BaseModel):
    """Chat message body."""

    chat_id: str
    message: str


def _new_token(sessions: dict[str, str]) -> str:
    """Return a fresh unguessable token with letters and digits."""

    while True:
        token = secrets.token_urlsafe(32)
        if (
            token not in sessions
            and any(char.isalpha() for char in token)
            and any(char.isdigit() for char in token)
        ):
            return token


def _max_messages_setting(max_messages: int | None) -> int:
    """Return the configured G15 per-customer rolling message limit."""

    if max_messages is not None:
        return int(max_messages)
    raw = os.getenv("MAX_MESSAGES_PER_10_MIN", str(_DEFAULT_MAX_MESSAGES))
    try:
        return int(raw)
    except ValueError:
        raise ValueError(
            "MAX_MESSAGES_PER_10_MIN must be a whole number."
        ) from None


def _login_key(customer_id: Any) -> str:
    """Return a stable in-memory key for a submitted login customer ID."""

    return customer_id if isinstance(customer_id, str) else str(customer_id)


def _prune_timestamps(
    timestamps: list[float], now: float, window_seconds: float
) -> list[float]:
    """Keep only timestamps still inside the rolling window."""

    cutoff = now - window_seconds
    return [timestamp for timestamp in timestamps if timestamp > cutoff]


def _default_search() -> Any:
    """Build the approved HelpSearch from environment settings."""

    index_name = os.getenv("PINECONE_INDEX_NAME")
    if not index_name:
        raise ValueError("PINECONE_INDEX_NAME is missing from your .env file.")
    raw_min_score = os.getenv("MIN_SCORE", "0.6")
    try:
        min_score = float(raw_min_score)
    except ValueError:
        raise ValueError("MIN_SCORE must be a number.") from None
    return HelpSearch(
        get_vector_client(),
        get_embeddings(),
        index_name=index_name,
        min_score=min_score,
    )


def _default_desk() -> Any:
    """Lazily build the Feature 06 ticket desk when none is injected."""

    try:
        tickets_module = importlib.import_module("copilot.tickets")
    except ModuleNotFoundError as error:
        if error.name == "copilot.tickets":
            raise RuntimeError(
                "The Feature 06 ticket desk is not available."
            ) from error
        raise
    ticket_desk = getattr(tickets_module, "TicketDesk", None)
    if ticket_desk is None:
        raise RuntimeError("The Feature 06 ticket desk is not available.")
    db_path = os.getenv("DB_PATH", "db/quickbasket.db")
    return ticket_desk(db_path=db_path)


def _default_origin(frontend_origin: str | None) -> str:
    """Return the single allowed browser origin, never a wildcard."""

    origin = (
        frontend_origin
        if frontend_origin is not None
        else os.getenv("FRONTEND_ORIGIN", "http://localhost:3000")
    )
    if not origin or origin == "*":
        raise ValueError("frontend_origin must be one specific website origin.")
    return origin


def _public_ticket(ticket: dict[str, Any]) -> dict[str, Any]:
    """Return only the five customer-visible ticket fields."""

    return {field: ticket.get(field, "") for field in _PUBLIC_TICKET_FIELDS}


def _attempted_customer_id(customer_id: Any) -> str | None:
    """Return a submitted login ID for attempted-only warning logging."""

    if customer_id is None:
        return None
    return customer_id if isinstance(customer_id, str) else str(customer_id)


def _safe_error_text(error: Exception) -> str:
    """Return a short sanitized error description for the log."""

    return redact_secrets(f"{type(error).__name__}: {error}")[:300]


def _ticket_priority(reason: str, result: dict[str, Any]) -> str:
    """Return the ticket priority for a log event."""

    priority = result.get("priority")
    if isinstance(priority, str) and priority:
        return priority
    return _TICKET_PRIORITIES.get(reason, "normal")


def _log_ticket_event(
    log_path: str | Path,
    result: dict[str, Any],
    customer_id: str,
    thread_id: str,
    reason: str,
) -> None:
    """Log a created ticket or an update to an existing ticket."""

    ticket_id = result.get("ticket_id")
    if not isinstance(ticket_id, str) or not ticket_id:
        return
    status = str(result.get("status", "open"))
    if result.get("existing"):
        log_event(
            log_path,
            "ticket_updated",
            level="INFO",
            customer_id=customer_id,
            thread_id=thread_id,
            ticket_id=ticket_id,
            status=status,
        )
        return
    log_event(
        log_path,
        "ticket_created",
        level="INFO",
        customer_id=customer_id,
        thread_id=thread_id,
        ticket_id=ticket_id,
        reason=reason,
        priority=_ticket_priority(reason, result),
    )


def _detect_handover(message: str) -> str | None:
    """Call the Feature 06 handover detector when its contract is present."""

    try:
        from copilot.tickets import detect_handover
    except ModuleNotFoundError as error:
        if error.name == "copilot.tickets":
            return None
        raise
    return detect_handover(message)


_TICKET_ACCEPTANCE_PHRASES = (
    "accept",
    "please create",
    "create a ticket",
    "create ticket",
    "create support ticket",
    "yes please",
)


def _is_ticket_acceptance(text: str) -> bool:
    """Detect if a customer message accepts a prior tool-error ticket offer.

    Per the provisional rule (spec section 7), a tool/help-center failure
    apologizes and offers a ticket; the ticket is created only when the
    customer accepts the offer.
    """

    lowered = text.lower()
    return any(phrase in lowered for phrase in _TICKET_ACCEPTANCE_PHRASES)


def _append_ticket_suffix(
    reply: str, ticket: dict[str, str]
) -> str:
    """End a reply with the ticket number, status and 24-hour promise."""

    ticket_id = str(ticket.get("ticket_id", ""))
    status = str(ticket.get("status", "open"))
    base = reply.rstrip()
    if (
        base.endswith(_TICKET_REPLY_SUFFIX)
        and ticket_id in base
        and status in base
    ):
        return base
    suffix = (
        f"Ticket {ticket_id} ({status}). {_TICKET_REPLY_SUFFIX}"
    )
    return f"{base}\n\n{suffix}" if base else suffix


def _safe_failure_result(
    desk: Any,
    log_path: str | Path,
    customer_id: str,
    thread_id: str,
    error: Exception,
    existing_ticket: dict[str, str] | None = None,
    redact_output: Callable[[str], str] | None = None,
) -> dict[str, Any]:
    """Build a safe 200 response after an expected dependency failure.

    Per the provisional rule (spec section 7), a tool/help-center failure
    apologizes and offers a ticket; the ticket is created only when the
    customer accepts the offer.
    """

    safe_error = _safe_error_text(error)
    if redact_output is not None:
        safe_error = redact_output(safe_error)
    log_event(
        log_path,
        "error",
        level="ERROR",
        customer_id=customer_id,
        thread_id=thread_id,
        where="chat",
        error=safe_error,
    )
    ticket = existing_ticket

    if ticket is not None:
        reply = (
            "Sorry, something went wrong while handling your request. "
            "I have created a support ticket for our team."
        )
        return {
            "reply": _append_ticket_suffix(reply, ticket),
            "sources": [],
            "ticket": ticket,
        }
    reply = (
        "Sorry, something went wrong while handling your request. "
        "Would you like me to create a support ticket for our team? "
        "Please try again later."
    )
    return {"reply": reply, "sources": [], "ticket": None}


def create_app(
    model: Any = None,
    store: Store | None = None,
    desk: Any = None,
    search: Any = None,
    customers: dict[str, dict[str, Any]] | None = None,
    log_path: str | Path = "logs/copilot.jsonl",
    frontend_origin: str | None = None,
    max_messages: int | None = None,
) -> FastAPI:
    """Create the QuickBasket customer backend with per-app sessions."""

    max_messages_value = _max_messages_setting(max_messages)
    selected_model = model if model is not None else get_model()
    selected_store = store if store is not None else Store(today=store_today())
    selected_desk = desk if desk is not None else _default_desk()
    selected_search = search if search is not None else _default_search()
    selected_customers = (
        customers if customers is not None else load_customers()
    )

    agent = build_customer_agent(
        selected_model,
        selected_store,
        selected_desk,
        selected_search,
        selected_customers,
        log_path=log_path,
    )
    sessions: dict[str, str] = {}
    chat_window: dict[str, list[float]] = {}
    login_failures: dict[str, list[float]] = {}
    login_locks: dict[str, float] = {}

    def redact_output(text: str) -> str:
        """Redact configured secrets and active session tokens from output."""

        redacted = redact_secrets(text)
        for token in sessions:
            if token and token in redacted:
                redacted = redacted.replace(token, "[REDACTED]")
        return redacted

    app = FastAPI(title="QuickBasket Customer Assistant")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[_default_origin(frontend_origin)],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def authenticate(
        authorization: str | None = Header(default=None),
    ) -> tuple[str, str]:
        """Return the authenticated customer ID and token, or raise 401."""

        if not authorization:
            raise HTTPException(status_code=401, detail="Not authenticated.")
        parts = authorization.split()
        if len(parts) != 2 or parts[0].lower() != "bearer":
            raise HTTPException(status_code=401, detail="Not authenticated.")
        token = parts[1]
        customer_id = sessions.get(token)
        if customer_id is None:
            raise HTTPException(status_code=401, detail="Not authenticated.")
        return customer_id, token

    @app.get("/api/health")
    def health() -> dict[str, str]:
        """Return the public health check."""

        return {"status": "ok"}

    @app.post("/api/login")
    def login(payload: LoginRequest) -> dict[str, str]:
        """Log in with a customer ID and the last four phone digits."""

        now = time.monotonic()
        login_key = _login_key(payload.customer_id)
        lock_expiry = login_locks.get(login_key)
        if lock_expiry is not None:
            if now < lock_expiry:
                log_event(
                    log_path,
                    "login",
                    level="WARNING",
                    ok=False,
                    attempted_customer_id=_attempted_customer_id(
                        payload.customer_id
                    ),
                )
                raise HTTPException(
                    status_code=429, detail=_LOGIN_LOCKED_DETAIL
                )
            login_locks.pop(login_key, None)
            login_failures.pop(login_key, None)

        recent_failures = _prune_timestamps(
            login_failures.get(login_key, []),
            now,
            _RATE_WINDOW_SECONDS,
        )
        if not check_login(
            selected_customers, payload.customer_id, payload.last4
        ):
            if isinstance(payload.last4, str) and len(payload.last4) == 4:
                recent_failures.append(now)
                if len(recent_failures) >= _MAX_FAILED_LOGINS:
                    login_locks[login_key] = now + _LOGIN_LOCK_SECONDS
                    login_failures.pop(login_key, None)
                else:
                    login_failures[login_key] = recent_failures
            log_event(
                log_path,
                "login",
                level="WARNING",
                ok=False,
                attempted_customer_id=_attempted_customer_id(
                    payload.customer_id
                ),
            )
            raise HTTPException(
                status_code=401, detail=_WRONG_LOGIN_DETAIL
            )

        login_failures.pop(login_key, None)
        login_locks.pop(login_key, None)
        customer_id = str(payload.customer_id)
        record = selected_customers[customer_id]
        token = _new_token(sessions)
        sessions[token] = customer_id
        log_event(
            log_path,
            "login",
            level="INFO",
            customer_id=customer_id,
            ok=True,
        )
        return {
            "token": token,
            "customer_id": customer_id,
            "name": str(record.get("name", "")),
        }

    @app.post("/api/logout")
    def logout(
        session: tuple[str, str] = Depends(authenticate),
    ) -> dict[str, bool]:
        """Invalidate only the presented session token."""

        _, token = session
        sessions.pop(token, None)
        return {"ok": True}

    @app.post("/api/chat")
    def chat(
        payload: ChatRequest,
        session: tuple[str, str] = Depends(authenticate),
    ) -> dict[str, Any]:
        """Run one authenticated customer chat message."""

        customer_id, _ = session
        now = time.monotonic()
        recent_messages = _prune_timestamps(
            chat_window.get(customer_id, []),
            now,
            _RATE_WINDOW_SECONDS,
        )
        if len(recent_messages) >= max_messages_value:
            chat_window[customer_id] = recent_messages
            log_event(
                log_path,
                "rate_limited",
                level="WARNING",
                customer_id=customer_id,
            )
            raise HTTPException(status_code=429, detail=_RATE_LIMIT_DETAIL)
        recent_messages.append(now)
        chat_window[customer_id] = recent_messages

        thread_id = f"{customer_id}:{payload.chat_id}"
        handover_ticket: dict[str, str] | None = None
        try:
            handover_reason = _detect_handover(payload.message)
            if handover_reason is not None:
                created = selected_desk.create(
                    customer_id=customer_id,
                    reason=handover_reason,
                    summary=_HANDOVER_SUMMARIES.get(
                        handover_reason,
                        "Customer requested support",
                    ),
                )
                if not isinstance(created, dict) or not created.get("ok"):
                    error_text = (
                        created.get("error")
                        if isinstance(created, dict)
                        else "Ticket desk returned no result."
                    )
                    raise ExpectedDependencyError(
                        str(error_text or "Ticket could not be created.")
                    )
                handover_ticket = {
                    "ticket_id": str(created["ticket_id"]),
                    "status": str(created.get("status", "open")),
                }
                log_event(
                    log_path,
                    "escalated",
                    level="INFO",
                    customer_id=customer_id,
                    thread_id=thread_id,
                    reason=handover_reason,
                    ticket_id=handover_ticket["ticket_id"],
                )
                _log_ticket_event(
                    log_path,
                    created,
                    customer_id,
                    thread_id,
                    handover_reason,
                )
            elif _is_ticket_acceptance(payload.message):
                created = selected_desk.create(
                    customer_id=customer_id,
                    reason="tool_error",
                    summary=(
                        "A QuickBasket service failed while handling a "
                        "customer request"
                    ),
                )
                if not isinstance(created, dict) or not created.get("ok"):
                    error_text = (
                        created.get("error")
                        if isinstance(created, dict)
                        else "Ticket desk returned no result."
                    )
                    raise ExpectedDependencyError(
                        str(error_text or "Ticket could not be created.")
                    )
                handover_ticket = {
                    "ticket_id": str(created["ticket_id"]),
                    "status": str(created.get("status", "open")),
                }
                log_event(
                    log_path,
                    "escalated",
                    level="INFO",
                    customer_id=customer_id,
                    thread_id=thread_id,
                    reason="tool_error",
                    ticket_id=handover_ticket["ticket_id"],
                )
                _log_ticket_event(
                    log_path,
                    created,
                    customer_id,
                    thread_id,
                    "tool_error",
                )
            result = chat_once(
                agent, customer_id, payload.chat_id, payload.message
            )
        except EXPECTED_DEPENDENCY_ERRORS as error:
            result = _safe_failure_result(
                selected_desk,
                log_path,
                customer_id,
                thread_id,
                error,
                handover_ticket,
                redact_output=redact_output,
            )
        except Exception as error:
            log_event(
                log_path,
                "error",
                level="ERROR",
                customer_id=customer_id,
                thread_id=thread_id,
                where="chat",
                error=redact_output(_safe_error_text(error)),
            )
            raise

        chat_ticket = result.get("ticket") if isinstance(result, dict) else None
        ticket: dict[str, str] | None = None
        selected = handover_ticket or chat_ticket
        if isinstance(selected, dict) and selected.get("ticket_id"):
            ticket = {
                "ticket_id": str(selected["ticket_id"]),
                "status": str(selected.get("status", "open")),
            }
        reply = (
            redact_output(str(result.get("reply", "")))
            if isinstance(result, dict)
            else ""
        )
        sources = (
            [
                redact_output(str(source))
                for source in result.get("sources") or []
            ]
            if isinstance(result, dict)
            else []
        )
        if ticket is not None:
            reply = _append_ticket_suffix(reply, ticket)
        return {
            "chat_id": payload.chat_id,
            "reply": reply,
            "sources": sources,
            "ticket": ticket,
        }

    @app.get("/api/tickets")
    def tickets(
        session: tuple[str, str] = Depends(authenticate),
    ) -> dict[str, list[dict[str, Any]]]:
        """Return this customer's own tickets with only five fields each."""

        customer_id, _ = session
        customer_tickets = selected_desk.for_customer(customer_id)
        return {
            "tickets": [
                _public_ticket(ticket) for ticket in customer_tickets
            ]
        }

    return app
