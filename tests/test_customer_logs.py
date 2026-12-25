"""Feature 05 customer logging and privacy tests (A12)."""

import json
from pathlib import Path
from typing import Any

from langchain_core.messages import AIMessage

from copilot.store import Store
from tests.fakes import (
    FakeChatModel,
    FakeTicketDesk,
    ensure_fake_tickets_contract_if_missing,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
PROJECT_DATE = "2026-12-21"


class _FakeSearch:
    def search(self, query: str) -> dict[str, Any]:
        return {"found": False, "results": [], "error": None}


def _make_client(
    tmp_path: Path, model: FakeChatModel
) -> tuple[Any, Path, Store, FakeTicketDesk]:
    ensure_fake_tickets_contract_if_missing()
    from fastapi.testclient import TestClient

    from copilot.api import create_app
    from copilot.customer_agent import load_customers

    store = Store(data_dir=str(REPO_ROOT / "data"), today=PROJECT_DATE)
    desk = FakeTicketDesk()
    log_path = tmp_path / "copilot.jsonl"
    app = create_app(
        model=model,
        store=store,
        desk=desk,
        search=_FakeSearch(),
        customers=load_customers(
            str(REPO_ROOT / "data" / "customers.json")
        ),
        log_path=log_path,
        frontend_origin="http://localhost:3000",
    )
    return TestClient(app), log_path, store, desk


def _login(
    client: Any, customer_id: str = "C-101", last4: str = "4567"
) -> Any:
    return client.post(
        "/api/login",
        json={"customer_id": customer_id, "last4": last4},
    )


def _token(client: Any, customer_id: str = "C-101", last4: str = "4567") -> str:
    response = _login(client, customer_id, last4)
    assert response.status_code == 200
    return response.json()["token"]


def _chat(
    client: Any, token: str, message: str, chat_id: str = "chat-1"
) -> Any:
    return client.post(
        "/api/chat",
        headers={"Authorization": f"Bearer {token}"},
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


def _raw_text(path: Path) -> str:
    if not path.is_file():
        return ""
    return path.read_text(encoding="utf-8")


def test_A12a_login_and_chat_log_fields_customer_id_no_secrets(
    tmp_path: Path,
) -> None:
    model = FakeChatModel(
        responses=[
            AIMessage(
                content="Hello! How can I help with your QuickBasket order?"
            )
        ]
    )
    client, log_path, _, _ = _make_client(tmp_path, model)
    token = _token(client)
    response = _chat(client, token, "Hello from the website", "chat-1")
    assert response.status_code == 200

    events = _read_events(log_path)
    assert events
    for event in events:
        assert {"time", "level", "event"} <= set(event)
        assert event.get("customer_id") == "C-101"

    login_events = [event for event in events if event["event"] == "login"]
    assert login_events
    login_event = login_events[-1]
    assert login_event["level"] == "INFO"
    assert login_event["customer_id"] == "C-101"
    assert login_event["ok"] is True

    chat_events = [
        event
        for event in events
        if event["event"] in {"message_in", "message_out"}
    ]
    assert {event["event"] for event in chat_events} == {
        "message_in",
        "message_out",
    }
    for event in chat_events:
        assert event["thread_id"] == "C-101:chat-1"
        assert event["customer_id"] == "C-101"

    raw = _raw_text(log_path)
    assert token not in raw
    assert "0300-1234567" not in raw
    assert "03001234567" not in raw
    assert "4567" not in raw


def test_A12b_failed_login_warning_attempted_id_no_phone(
    tmp_path: Path,
) -> None:
    model = FakeChatModel(responses=[])
    client, log_path, _, _ = _make_client(tmp_path, model)
    response = _login(client, "C-101", "0000")
    assert response.status_code == 401

    events = _read_events(log_path)
    login_events = [event for event in events if event["event"] == "login"]
    assert login_events
    failed = login_events[-1]
    assert {"time", "level", "event"} <= set(failed)
    assert failed["level"] == "WARNING"
    assert failed["ok"] is False
    assert "customer_id" not in failed
    attempted_values = [
        value
        for key, value in failed.items()
        if ("attempt" in key.lower() or "submitted" in key.lower())
    ]
    assert "C-101" in attempted_values

    raw = _raw_text(log_path)
    details_text = json.dumps(
        {
            key: value
            for key, value in failed.items()
            if key not in {"time", "level", "event"}
        }
    )
    assert "0000" not in details_text
    assert "0300-1234567" not in raw
    assert "1234567" not in raw


def test_A12c_refund_paid_log_customer_id_refund_id_amount(
    tmp_path: Path,
) -> None:
    model = FakeChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "request_refund",
                        "args": {
                            "order_id": "QB-1001",
                            "sku": "F-102",
                            "reason": "damaged",
                        },
                        "id": "call_refund",
                        "type": "tool_call",
                    }
                ],
            ),
            AIMessage(
                content="Your refund of Rs 520 has been approved."
            ),
        ]
    )
    client, log_path, store, _ = _make_client(tmp_path, model)
    token = _token(client)
    response = _chat(
        client, token, "The milk was damaged, please refund it.", "chat-refund"
    )
    assert response.status_code == 200
    refunds = store.list_refunds()
    assert refunds
    assert refunds[0]["refund_id"] == "RF-0001"
    assert refunds[0]["amount"] == 520

    events = _read_events(log_path)
    refund_events = [
        event for event in events if event["event"] == "refund_paid"
    ]
    assert refund_events
    refund_event = refund_events[-1]
    assert refund_event["level"] == "INFO"
    assert refund_event["customer_id"] == "C-101"
    assert refund_event["refund_id"] == "RF-0001"
    assert refund_event["amount"] == 520
    assert token not in _raw_text(log_path)


def test_edge_logs_mask_phone_digits_and_never_log_tokens(
    tmp_path: Path,
) -> None:
    model = FakeChatModel(
        responses=[
            AIMessage(
                content="We will contact you at 0300-1234567."
            )
        ]
    )
    client, log_path, _, _ = _make_client(tmp_path, model)
    token = _token(client)
    response = _chat(
        client,
        token,
        "Please call me at 0300-1234567 about order QB-1001.",
        "chat-pii",
    )
    assert response.status_code == 200

    raw = _raw_text(log_path)
    assert "[PHONE]" in raw
    assert "0300-1234567" not in raw
    assert "03001234567" not in raw
    assert token not in raw

    events = _read_events(log_path)
    message_events = [
        event
        for event in events
        if event["event"] in {"message_in", "message_out"}
    ]
    assert {
        event["event"] for event in message_events
    } == {"message_in", "message_out"}
    for event in message_events:
        event_text = json.dumps(event)
        assert "0300-1234567" not in event_text
        assert "03001234567" not in event_text
        assert "[PHONE]" in str(event.get("text", ""))
        assert event.get("thread_id") == "C-101:chat-pii"
        assert event.get("customer_id") == "C-101"
