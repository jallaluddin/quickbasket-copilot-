"""FastAPI backend for the QuickBasket customer assistant."""

import importlib
import os
import secrets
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
    build_customer_agent,
    chat_once,
    check_login,
    load_customers,
)
from copilot.knowledge import HelpSearch
from copilot.store import Store

_WRONG_LOGIN_DETAIL = "Wrong customer ID or digits."
_PUBLIC_TICKET_FIELDS = (
    "ticket_id",
    "status",
    "summary",
    "order_id",
    "staff_reply",
)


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

    del max_messages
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

        if not check_login(
            selected_customers, payload.customer_id, payload.last4
        ):
            raise HTTPException(
                status_code=401, detail=_WRONG_LOGIN_DETAIL
            )
        customer_id = str(payload.customer_id)
        record = selected_customers[customer_id]
        token = _new_token(sessions)
        sessions[token] = customer_id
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
        result = chat_once(
            agent, customer_id, payload.chat_id, payload.message
        )
        return {
            "chat_id": payload.chat_id,
            "reply": result["reply"],
            "sources": result["sources"],
            "ticket": result["ticket"],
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
