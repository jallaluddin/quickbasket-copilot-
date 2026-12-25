"""Feature 05 FastAPI backend tests for login, sessions, contracts and CORS."""

import json
import re
from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import AIMessage

from copilot.store import Store
from tests.fakes import (
    FakeChatModel,
    FakeTicketDesk,
    ensure_fake_tickets_contract_if_missing,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
PROJECT_DATE = "2026-12-21"
WRONG_LOGIN = {"detail": "Wrong customer ID or digits."}


class _FakeSearch:
    """HelpSearch-compatible fake used by API tests."""

    def __init__(
        self,
        result: dict[str, Any] | None = None,
        error: Exception | None = None,
    ) -> None:
        self.result = result or {"found": False, "results": [], "error": None}
        self.error = error
        self.queries: list[str] = []

    def search(self, query: str) -> dict[str, Any]:
        self.queries.append(query)
        if self.error is not None:
            raise self.error
        return self.result


class _Harness:
    def __init__(
        self,
        client: Any,
        model: FakeChatModel,
        store: Store,
        desk: FakeTicketDesk,
        log_path: Path,
    ) -> None:
        self.client = client
        self.model = model
        self.store = store
        self.desk = desk
        self.log_path = log_path


def _harness(
    tmp_path: Path,
    *,
    model: FakeChatModel | None = None,
    desk: FakeTicketDesk | None = None,
    store: Store | None = None,
    search: Any = None,
    frontend_origin: str = "http://localhost:3000",
    raise_server_exceptions: bool = True,
    use_default_model: bool = True,
) -> _Harness:
    ensure_fake_tickets_contract_if_missing()
    from fastapi.testclient import TestClient

    from copilot.api import create_app
    from copilot.customer_agent import load_customers

    selected_store = store or Store(
        data_dir=str(REPO_ROOT / "data"), today=PROJECT_DATE
    )
    selected_desk = desk if desk is not None else FakeTicketDesk()
    selected_search = search if search is not None else _FakeSearch()
    selected_customers = load_customers(
        str(REPO_ROOT / "data" / "customers.json")
    )
    if model is None:
        model = (
            FakeChatModel(
                responses=[AIMessage(content="Hello from QuickBasket.")]
            )
            if use_default_model
            else FakeChatModel(responses=[])
        )
    log_path = tmp_path / "copilot.jsonl"
    app = create_app(
        model=model,
        store=selected_store,
        desk=selected_desk,
        search=selected_search,
        customers=selected_customers,
        log_path=log_path,
        frontend_origin=frontend_origin,
    )
    client = TestClient(
        app, raise_server_exceptions=raise_server_exceptions
    )
    return _Harness(
        client, model, selected_store, selected_desk, log_path
    )


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _login(
    client: Any, customer_id: str = "C-101", last4: str = "4567"
) -> Any:
    return client.post(
        "/api/login",
        json={"customer_id": customer_id, "last4": last4},
    )


def _token(
    client: Any, customer_id: str = "C-101", last4: str = "4567"
) -> str:
    response = _login(client, customer_id, last4)
    assert response.status_code == 200, response.text
    return response.json()["token"]


def _chat(
    client: Any,
    token: str | None,
    message: str,
    chat_id: str = "chat-1",
) -> Any:
    headers = _headers(token) if token is not None else {}
    return client.post(
        "/api/chat",
        headers=headers,
        json={"chat_id": chat_id, "message": message},
    )


def _read_events(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


# Task 5 (RED): A1, A2, A8, A10


def test_A1a_login_success_returns_token_customer_id_name(
    tmp_path: Path,
) -> None:
    h = _harness(tmp_path)
    response = _login(h.client, "C-101", "4567")

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"token", "customer_id", "name"}
    assert body["customer_id"] == "C-101"
    assert body["name"] == "Ayesha Siddiqui"
    assert isinstance(body["token"], str) and body["token"]
    assert body["token"] not in {"C-101", "4567"}


def test_A1b_wrong_last4_same_401_message(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    response = _login(h.client, "C-101", "0000")

    assert response.status_code == 401
    assert response.json() == WRONG_LOGIN


def test_A1c_unknown_customer_same_401_message(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    response = _login(h.client, "C-999", "4567")

    assert response.status_code == 401
    assert response.json() == WRONG_LOGIN


def test_A1d_full_phone_or_wrong_last4_rejected(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    for last4 in ("0391-2012344", "2345"):
        response = _login(h.client, "C-108", last4)
        assert response.status_code == 401
        assert response.json() == WRONG_LOGIN


def test_edge_login_invalid_last4_forms_same_401(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    forms = [
        ("C-101", ""),
        ("C-101", "567"),
        ("C-101", "45670"),
        ("C-101", " 4567"),
        ("C-101", "4567 "),
        ("C-101", "45a7"),
        ("C-101", "0300-1234567"),
        ("", "4567"),
        ("C-999", "0000"),
    ]
    for customer_id, last4 in forms:
        response = _login(h.client, customer_id, last4)
        assert response.status_code == 401, (customer_id, last4)
        assert response.json() == WRONG_LOGIN, (customer_id, last4)


def test_A2a_two_logins_return_different_random_tokens(
    tmp_path: Path,
) -> None:
    h = _harness(tmp_path)
    first = _login(h.client, "C-101", "4567")
    second = _login(h.client, "C-101", "4567")

    assert first.status_code == 200
    assert second.status_code == 200
    token1 = first.json()["token"]
    token2 = second.json()["token"]
    assert token1 != token2
    for token in (token1, token2):
        assert isinstance(token, str)
        assert len(token) >= 16
        assert token not in {"C-101", "4567"}
        assert any(char.isalpha() for char in token)
        assert any(char.isdigit() for char in token)
        response = h.client.get("/api/tickets", headers=_headers(token))
        assert response.status_code == 200


def test_A2b_missing_token_chat_and_tickets_401(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    chat = _chat(h.client, None, "Hello")
    tickets = h.client.get("/api/tickets")

    assert chat.status_code == 401
    assert tickets.status_code == 401
    chat_body = chat.json()
    tickets_body = tickets.json()
    assert "reply" not in chat_body and "sources" not in chat_body
    assert "tickets" not in tickets_body
    assert "QB-1001" not in json.dumps(chat_body)
    assert "QB-1001" not in json.dumps(tickets_body)


def test_A2c_unknown_token_401(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    bad = _headers("not-a-real-token")
    chat = h.client.post(
        "/api/chat",
        headers=bad,
        json={"chat_id": "chat-1", "message": "Hello"},
    )
    tickets = h.client.get("/api/tickets", headers=bad)

    assert chat.status_code == 401
    assert tickets.status_code == 401
    assert "tickets" not in tickets.json()


def test_A2d_logout_token_invalid_for_chat_and_tickets(
    tmp_path: Path,
) -> None:
    h = _harness(tmp_path)
    token = _token(h.client)
    logout = h.client.post("/api/logout", headers=_headers(token))
    assert logout.status_code == 200
    assert logout.json() == {"ok": True}

    chat = _chat(h.client, token, "Hello after logout")
    tickets = h.client.get("/api/tickets", headers=_headers(token))
    assert chat.status_code == 401
    assert tickets.status_code == 401


def test_edge_logout_only_current_token_invalidated(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    first_token = _token(h.client)
    second_token = _token(h.client)

    logout = h.client.post(
        "/api/logout", headers=_headers(first_token)
    )
    assert logout.status_code == 200
    assert logout.json() == {"ok": True}

    assert (
        h.client.get(
            "/api/tickets", headers=_headers(first_token)
        ).status_code
        == 401
    )
    assert (
        h.client.get(
            "/api/tickets", headers=_headers(second_token)
        ).status_code
        == 200
    )


def test_A8a_health_no_token_ok(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    response = h.client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_A8b_chat_and_tickets_contract(tmp_path: Path) -> None:
    desk = FakeTicketDesk()
    desk.create(
        customer_id="C-101",
        reason="asked_for_human",
        summary="C-101 ticket",
        order_id="QB-1001",
    )
    desk.create(
        customer_id="C-108",
        reason="asked_for_human",
        summary="C-108 private ticket",
        order_id="QB-1008",
    )
    model = FakeChatModel(
        responses=[AIMessage(content="Hello from QuickBasket.")]
    )
    h = _harness(tmp_path, model=model, desk=desk)
    token = _token(h.client)

    chat = _chat(h.client, token, "Hello", "chat-1")
    assert chat.status_code == 200
    assert chat.json() == {
        "chat_id": "chat-1",
        "reply": "Hello from QuickBasket.",
        "sources": [],
        "ticket": None,
    }
    tickets = h.client.get("/api/tickets", headers=_headers(token))
    assert tickets.status_code == 200
    body = tickets.json()
    assert set(body) == {"tickets"}
    assert [ticket["ticket_id"] for ticket in body["tickets"]] == ["T-0001"]
    assert body["tickets"][0]["summary"] == "C-101 ticket"
    assert "C-108 private ticket" not in json.dumps(body)


def test_A8c_tickets_five_fields_and_isolation(tmp_path: Path) -> None:
    desk = FakeTicketDesk()
    desk.create(
        customer_id="C-101",
        reason="asked_for_human",
        summary="Need help with QB-1001",
        order_id="QB-1001",
    )
    h = _harness(tmp_path, desk=desk)
    token_c101 = _token(h.client, "C-101", "4567")
    token_c108 = _token(h.client, "C-108", "2344")

    first = h.client.get(
        "/api/tickets", headers=_headers(token_c101)
    )
    second = h.client.get(
        "/api/tickets", headers=_headers(token_c108)
    )
    assert first.status_code == 200
    assert second.status_code == 200
    tickets = first.json()["tickets"]
    assert tickets == [
        {
            "ticket_id": "T-0001",
            "status": "open",
            "summary": "Need help with QB-1001",
            "order_id": "QB-1001",
            "staff_reply": "",
        }
    ]
    assert set(tickets[0]) == {
        "ticket_id",
        "status",
        "summary",
        "order_id",
        "staff_reply",
    }
    assert second.json() == {"tickets": []}


def test_A8d_logout_bearer_header_ok_invalidates(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    token = _token(h.client)
    response = h.client.post(
        "/api/logout", headers=_headers(token)
    )
    assert response.status_code == 200
    assert response.json() == {"ok": True}
    later = h.client.get("/api/tickets", headers=_headers(token))
    assert later.status_code == 401


def test_A10a_protected_endpoints_401_no_data(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    requests = [
        (
            "POST",
            "/api/chat",
            {"json": {"chat_id": "chat-1", "message": "Hello"}},
        ),
        ("GET", "/api/tickets", {}),
        ("POST", "/api/logout", {}),
    ]
    for method, path, kwargs in requests:
        for headers in ({}, _headers("bad-token")):
            response = h.client.request(
                method, path, headers=headers, **kwargs
            )
            assert response.status_code == 401, (method, path, headers)
            body_text = response.text
            for forbidden in (
                "QB-1001",
                "Ayesha Siddiqui",
                '"tickets"',
                '"reply"',
            ):
                assert forbidden not in body_text


def test_A10b_cors_configured_origin_only_auth_required(
    tmp_path: Path,
) -> None:
    allowed_origin = "http://localhost:3000"
    evil_origin = "https://evil.example"
    h = _harness(tmp_path, frontend_origin=allowed_origin)

    preflight_headers = {
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "authorization,content-type",
    }
    allowed = h.client.options(
        "/api/chat",
        headers={"Origin": allowed_origin, **preflight_headers},
    )
    assert allowed.status_code in {200, 204}
    assert (
        allowed.headers.get("access-control-allow-origin")
        == allowed_origin
    )

    evil = h.client.options(
        "/api/chat",
        headers={"Origin": evil_origin, **preflight_headers},
    )
    evil_allow = evil.headers.get("access-control-allow-origin")
    assert evil_allow not in {evil_origin, "*", allowed_origin}

    allowed_simple = h.client.get(
        "/api/health", headers={"Origin": allowed_origin}
    )
    assert allowed_simple.status_code == 200
    assert (
        allowed_simple.headers.get("access-control-allow-origin")
        == allowed_origin
    )
    evil_simple = h.client.get(
        "/api/health", headers={"Origin": evil_origin}
    )
    assert evil_simple.headers.get("access-control-allow-origin") not in {
        evil_origin,
        "*",
    }

    assert (
        h.client.get(
            "/api/tickets", headers={"Origin": allowed_origin}
        ).status_code
        == 401
    )
    assert (
        h.client.get(
            "/api/tickets", headers={"Origin": evil_origin}
        ).status_code
        == 401
    )
    assert (
        _chat(h.client, None, "Hello").status_code == 401
    )

    token = _token(h.client)
    direct = h.client.get(
        "/api/tickets",
        headers={**_headers(token), "Origin": evil_origin},
    )
    assert direct.status_code == 200
    assert h.client.get(
        "/api/tickets", headers=_headers(token)
    ).status_code == 200


# Task 7 (RED): A8, A9, A11, A12 (API paths)


def _tool_call_message(
    tool_name: str, args: dict[str, Any], call_id: str = "call_1"
) -> AIMessage:
    return AIMessage(
        content="",
        tool_calls=[
            {
                "name": tool_name,
                "args": args,
                "id": call_id,
                "type": "tool_call",
            }
        ],
    )


def _assert_safe_failure_response(
    response: Any, raw_markers: list[str]
) -> dict[str, Any]:
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"chat_id", "reply", "sources", "ticket"}
    reply = body["reply"]
    assert "sorry" in reply.lower() or "apolog" in reply.lower()
    assert "ticket" in reply.lower() or body["ticket"] is not None
    for marker in raw_markers:
        assert marker not in reply
        assert marker not in response.text
    return body


def test_A9b_handover_reply_ticket_and_24h_suffix(tmp_path: Path) -> None:
    model = FakeChatModel(
        responses=[
            AIMessage(
                content="I can connect you with our support team."
            )
        ]
    )
    h = _harness(tmp_path, model=model)
    token = _token(h.client)
    response = _chat(
        h.client, token, "I want to talk to a person", "chat-handover"
    )
    assert response.status_code == 200
    body = response.json()
    assert body["chat_id"] == "chat-handover"
    assert body["ticket"] == {"ticket_id": "T-0001", "status": "open"}
    reply = body["reply"]
    assert reply.endswith("Our team replies within 24 hours.")
    assert "T-0001" in reply
    assert "open" in reply
    assert "I can connect you" in reply
    assert h.desk.create_calls
    assert h.desk.create_calls[0]["customer_id"] == "C-101"
    assert h.desk.create_calls[0]["reason"] in {
        "asked_for_human",
        "safety",
        "legal",
    }
    assert any(
        event.get("event") == "escalated"
        or event.get("event") == "ticket_created"
        for event in _read_events(h.log_path)
    )


def test_A11a_help_failure_apology_ticket_offer_200_logged(
    tmp_path: Path,
) -> None:
    search = _FakeSearch(
        error=ConnectionError(
            "Pinecone unreachable BOOM-RAW-ERROR at secret-host"
        )
    )
    model = FakeChatModel(
        responses=[
            _tool_call_message(
                "search_help", {"query": "How are refunds approved?"}
            ),
            AIMessage(
                content=(
                    "Sorry, the help center is unavailable right now. "
                    "I can offer to create a support ticket for you."
                )
            ),
        ]
    )
    h = _harness(tmp_path, model=model, search=search)
    token = _token(h.client)
    response = _chat(
        h.client, token, "How are refunds approved?", "chat-help-fail"
    )
    _assert_safe_failure_response(
        response, ["BOOM-RAW-ERROR", "secret-host", "Traceback"]
    )
    events = _read_events(h.log_path)
    assert any(
        event.get("event") == "error"
        and event.get("level") == "ERROR"
        for event in events
    )


def test_A11b_store_failure_apology_ticket_offer_200_logged(
    tmp_path: Path,
) -> None:
    store = Store(data_dir=str(REPO_ROOT / "data"), today=PROJECT_DATE)

    def failing_get_order(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("database lookup BOOM-STORE-ERROR")

    store.get_order = failing_get_order  # type: ignore[method-assign]
    model = FakeChatModel(
        responses=[
            _tool_call_message("get_order", {"order_id": "QB-1001"}),
            AIMessage(
                content=(
                    "Sorry, I could not look up your order right now. "
                    "I can offer a support ticket for this problem."
                )
            ),
        ]
    )
    h = _harness(tmp_path, model=model, store=store)
    token = _token(h.client)
    response = _chat(
        h.client, token, "Please check my order QB-1001", "chat-store-fail"
    )
    _assert_safe_failure_response(
        response, ["BOOM-STORE-ERROR", "RuntimeError", "Traceback"]
    )
    events = _read_events(h.log_path)
    assert any(
        event.get("event") == "error"
        and event.get("level") == "ERROR"
        for event in events
    )


def test_A11c_ticket_creation_failure_apology_retry_no_claim(
    tmp_path: Path,
) -> None:
    store = Store(data_dir=str(REPO_ROOT / "data"), today=PROJECT_DATE)

    def failing_get_order(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("store unavailable RAW-STORE-FAIL")

    store.get_order = failing_get_order  # type: ignore[method-assign]
    desk = FakeTicketDesk()
    desk.fail_create = True
    model = FakeChatModel(
        responses=[
            _tool_call_message("get_order", {"order_id": "QB-1001"}),
            _tool_call_message(
                "create_ticket",
                {
                    "summary": "Order lookup failed",
                    "reason": "not_found",
                    "order_id": None,
                },
                "call_2",
            ),
            AIMessage(
                content=(
                    "Sorry, we could not create a ticket right now. "
                    "Please try again later."
                )
            ),
        ]
    )
    h = _harness(tmp_path, model=model, store=store, desk=desk)
    token = _token(h.client)
    response = _chat(
        h.client, token, "Please check my order QB-1001", "chat-ticket-fail"
    )
    body = _assert_safe_failure_response(
        response,
        [
            "RAW-STORE-FAIL",
            "Fake ticket desk create failed",
            "ConnectionError",
            "RuntimeError",
            "Traceback",
        ],
    )
    reply = body["reply"]
    assert body["ticket"] is None
    assert "try again" in reply.lower() or "later" in reply.lower()
    assert re.search(r"T-\d{4}", reply) is None
    assert "ticket was created" not in reply.lower()
    assert "created a ticket" not in reply.lower()
    assert desk.create_calls, "The backend did not attempt to create a ticket."
    events = _read_events(h.log_path)
    assert any(
        event.get("event") == "error"
        and event.get("level") == "ERROR"
        for event in events
    )


def test_A11d_programming_defect_500_logged_not_hidden(
    tmp_path: Path,
) -> None:
    store = Store(data_dir=str(REPO_ROOT / "data"), today=PROJECT_DATE)

    def defective_get_order(*args: Any, **kwargs: Any) -> Any:
        raise ZeroDivisionError("programming defect BOOM-ZERO")

    store.get_order = defective_get_order  # type: ignore[method-assign]
    model = FakeChatModel(
        responses=[
            _tool_call_message("get_order", {"order_id": "QB-1001"}),
            AIMessage(content="This reply must not hide the defect."),
        ]
    )
    h = _harness(
        tmp_path,
        model=model,
        store=store,
        raise_server_exceptions=False,
    )
    token = _token(h.client)
    response = _chat(
        h.client, token, "Please check my order QB-1001", "chat-defect"
    )
    assert response.status_code == 500
    assert "BOOM-ZERO" not in response.text
    assert "Sorry, the tool" not in response.text
    assert "support ticket" not in response.text.lower()
    events = _read_events(h.log_path)
    assert any(
        event.get("event") == "error"
        and event.get("level") == "ERROR"
        for event in events
    )


def test_edge_expected_failure_then_later_message_works(
    tmp_path: Path,
) -> None:
    store = Store(data_dir=str(REPO_ROOT / "data"), today=PROJECT_DATE)
    original_get_order = store.get_order
    state = {"failed": False}

    def fail_once(order_id: str) -> Any:
        if not state["failed"]:
            state["failed"] = True
            raise ConnectionError("temporary backend failure RAW-FLAKY")
        return original_get_order(order_id)

    store.get_order = fail_once  # type: ignore[method-assign]
    model = FakeChatModel(
        responses=[
            _tool_call_message("get_order", {"order_id": "QB-1001"}),
            AIMessage(
                content=(
                    "Sorry, I could not check your order right now. "
                    "I can offer a support ticket for this problem."
                )
            ),
        ]
    )
    h = _harness(tmp_path, model=model, store=store)
    token = _token(h.client)

    first = _chat(
        h.client, token, "Please check QB-1001", "chat-recover"
    )
    assert first.status_code == 200
    first_reply = first.json()["reply"]
    assert "sorry" in first_reply.lower() or "apolog" in first_reply.lower()
    assert (
        "ticket" in first_reply.lower()
        or first.json()["ticket"] is not None
    )
    assert "RAW-FLAKY" not in first.text

    model.responses = list(model.responses[: model.response_index]) + [
        _tool_call_message("get_order", {"order_id": "QB-1001"}, "call_retry"),
        AIMessage(content="Your order QB-1001 is delivered."),
    ]
    second = _chat(
        h.client, token, "Please check QB-1001 again", "chat-recover"
    )
    assert second.status_code == 200
    second_reply = second.json()["reply"]
    assert "QB-1001" in second_reply
    assert "delivered" in second_reply
    assert "sorry" not in second_reply.lower()
    assert any(
        event.get("event") == "error"
        and event.get("level") == "ERROR"
        for event in _read_events(h.log_path)
    )
