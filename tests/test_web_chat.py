"""Feature 07 Task 1: Next.js login and authentication contract checks."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from langchain_core.messages import AIMessage

from copilot.store import Store
from copilot.tickets import TicketDesk
from tests.fakes import (
    FakeChatModel,
    FakeTicketDesk,
    ensure_fake_tickets_contract_if_missing,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
WEB_ROOT = REPO_ROOT / "web"
APP_ROOT = WEB_ROOT / "app"
API_SOURCE = REPO_ROOT / "copilot" / "api.py"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _app_source() -> str:
    return _read(APP_ROOT / "login-form.tsx")


def _frontend_source_files() -> list[Path]:
    files: list[Path] = []
    for path in WEB_ROOT.rglob("*"):
        if not path.is_file():
            continue
        if any(
            part in {".next", "node_modules"}
            for part in path.relative_to(WEB_ROOT).parts
        ):
            continue
        if path.suffix.lower() in {
            ".ts",
            ".tsx",
            ".js",
            ".mjs",
            ".css",
            ".json",
        }:
            files.append(path)
    return files


def test_next_app_uses_typescript_tailwind_and_app_router() -> None:
    package = json.loads(_read(WEB_ROOT / "package.json"))
    dependencies = package.get("dependencies", {})
    dev_dependencies = package.get("devDependencies", {})

    assert "next" in dependencies
    assert "react" in dependencies
    assert "react-dom" in dependencies
    assert "typescript" in dev_dependencies
    assert "tailwindcss" in dev_dependencies
    assert (WEB_ROOT / "tsconfig.json").is_file()
    assert (WEB_ROOT / "next.config.ts").is_file()
    assert (APP_ROOT / "layout.tsx").is_file()
    assert (APP_ROOT / "page.tsx").is_file()
    assert (APP_ROOT / "globals.css").is_file()


def test_tailwind_is_loaded_by_root_layout() -> None:
    layout = _read(APP_ROOT / "layout.tsx")
    globals_css = _read(APP_ROOT / "globals.css")

    assert 'import "./globals.css"' in layout
    assert '@import "tailwindcss"' in globals_css


def test_next_config_proxies_api_requests_to_fastapi_backend() -> None:
    config = _read(WEB_ROOT / "next.config.ts")

    assert "rewrites" in config
    assert "/api/:path*" in config
    assert "BACKEND_URL" in config
    assert "http://localhost:8000" in config
    assert "${backendUrl}/api/:path*" in config


def test_app_router_page_renders_login_form_component() -> None:
    page = _read(APP_ROOT / "page.tsx")

    assert "LoginForm" in page
    assert 'from "./login-form"' in page or "from './login-form'" in page


def test_login_form_is_a_client_component() -> None:
    source = _app_source().lstrip()

    assert source.startswith('"use client"') or source.startswith("'use client'")


def test_login_form_has_required_fields_and_clear_error_area() -> None:
    source = _app_source()

    assert 'htmlFor="customer-id"' in source
    assert 'id="customer-id"' in source
    assert 'htmlFor="last4"' in source
    assert 'id="last4"' in source
    assert 'type="submit"' in source
    assert 'role="alert"' in source


def test_login_posts_credentials_to_existing_login_endpoint() -> None:
    source = _app_source()

    assert 'fetch("/api/login"' in source
    assert 'method: "POST"' in source
    assert '"Content-Type": "application/json"' in source
    assert "customer_id" in source
    assert "last4" in source
    assert "JSON.stringify" in source


def test_login_401_uses_identical_backend_failure_message() -> None:
    source = _app_source()

    assert "Wrong customer ID or digits." in source
    assert "response.status === 401" in source
    assert ".detail" in source


def test_login_rejects_empty_fields_before_requesting_backend() -> None:
    source = _app_source()

    assert "trim()" in source
    assert "isSubmitting" in source
    assert "disabled={isSubmitting}" in source


def test_session_token_is_held_only_in_react_memory() -> None:
    source = _app_source()
    forbidden_storage = (
        "localStorage",
        "sessionStorage",
        "document.cookie",
        "indexedDB",
        "URLSearchParams",
        "useSearchParams",
        "window.location",
        "console.",
        "dangerouslySetInnerHTML",
    )

    assert "useState" in source
    assert "setSession" in source
    for forbidden in forbidden_storage:
        assert forbidden not in source


def test_logout_calls_backend_and_clears_browser_session_state() -> None:
    source = _app_source()

    assert 'fetch("/api/logout"' in source
    assert "Authorization" in source
    assert "Bearer" in source
    assert "setSession(null)" in source


def test_frontend_source_contains_no_backend_secrets_or_external_model_urls() -> None:
    secret_pattern = re.compile(
        r"GOOGLE_API_KEY|PINECONE_API_KEY|AIza[0-9A-Za-z_-]{20,}"
        r"|generativelanguage\.googleapis\.com|pinecone\.io"
    )

    for path in _frontend_source_files():
        source = _read(path)
        assert secret_pattern.search(source) is None, path
        assert "http://localhost:8000" not in source or path.name == "next.config.ts"


def test_obsolete_static_frontend_mount_and_plain_assets_are_removed() -> None:
    api_source = _read(API_SOURCE)

    assert "StaticFiles" not in api_source
    assert 'app.mount("/web"' not in api_source
    assert not (WEB_ROOT / "chat.html").exists()
    assert not (WEB_ROOT / "chat.js").exists()
    assert not (WEB_ROOT / "chat.css").exists()


# Task 3 (RED): W2-a..W2-k and W3-a..W3-d chat and sources contracts.
#
# API tests exercise the real FastAPI routes with offline fakes. Frontend
# contract checks inspect source text only; they do not prove runtime browser
# behaviour, which is reserved for the final manual verification task.


class _HelpSearchFake:
    """HelpSearch-compatible offline fake for chat source tests."""

    def __init__(
        self,
        result: dict[str, Any] | None = None,
        error: Exception | None = None,
    ) -> None:
        self.result = result or {
            "found": False,
            "results": [],
            "error": None,
        }
        self.error = error
        self.queries: list[str] = []

    def search(self, query: str) -> dict[str, Any]:
        self.queries.append(query)
        if self.error is not None:
            raise self.error
        return self.result


class _ChatHarness:
    """Bundles a FastAPI TestClient with its offline test doubles."""

    def __init__(
        self,
        client: Any,
        model: FakeChatModel,
        desk: FakeTicketDesk | TicketDesk,
        search: _HelpSearchFake,
        log_path: Path,
    ) -> None:
        self.client = client
        self.model = model
        self.desk = desk
        self.search = search
        self.log_path = log_path


def _chat_harness(
    tmp_path: Path,
    *,
    model: FakeChatModel,
    desk: FakeTicketDesk | TicketDesk | None = None,
    search: _HelpSearchFake | None = None,
) -> _ChatHarness:
    ensure_fake_tickets_contract_if_missing()
    from fastapi.testclient import TestClient

    from copilot.api import create_app
    from copilot.customer_agent import load_customers

    selected_store = Store(
        data_dir=str(REPO_ROOT / "data"), today="2026-12-21"
    )
    selected_desk = desk if desk is not None else FakeTicketDesk()
    selected_search = search if search is not None else _HelpSearchFake()
    selected_customers = load_customers(
        str(REPO_ROOT / "data" / "customers.json")
    )
    log_path = tmp_path / "copilot.jsonl"
    app = create_app(
        model=model,
        store=selected_store,
        desk=selected_desk,
        search=selected_search,
        customers=selected_customers,
        log_path=log_path,
        frontend_origin="http://localhost:3000",
    )
    client = TestClient(app)
    return _ChatHarness(
        client, model, selected_desk, selected_search, log_path
    )


def _login_token(
    client: Any,
    customer_id: str = "C-101",
    last4: str = "4567",
) -> str:
    response = client.post(
        "/api/login",
        json={"customer_id": customer_id, "last4": last4},
    )
    assert response.status_code == 200, response.text
    return str(response.json()["token"])


def _post_chat(
    client: Any,
    token: str,
    message: str,
    chat_id: str = "chat-1",
) -> Any:
    return client.post(
        "/api/chat",
        headers={"Authorization": f"Bearer {token}"},
        json={"chat_id": chat_id, "message": message},
    )


def _message_text(message: Any) -> str:
    content = getattr(message, "content", message)
    if isinstance(content, str):
        return content
    return json.dumps(content, ensure_ascii=False, default=str)


def _joined_messages(messages: list[Any]) -> str:
    return "\n".join(_message_text(message) for message in messages)


def _tool_call_message(
    tool_name: str,
    args: dict[str, Any],
    call_id: str = "call_1",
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


def _help_source_result(source: str) -> dict[str, Any]:
    return {
        "found": True,
        "results": [
            {
                "text": (
                    "Refunds of Rs 1,000 or less are approved automatically "
                    "when every rule is met."
                ),
                "source": source,
                "file": "07-refund-policy.md",
                "score": 0.95,
            }
        ],
        "error": None,
    }


def _frontend_app_sources() -> list[tuple[Path, str]]:
    sources: list[tuple[Path, str]] = []
    for path in sorted(APP_ROOT.rglob("*")):
        if path.is_file() and path.suffix.lower() in {".ts", ".tsx"}:
            sources.append((path, _read(path)))
    return sources


def _chat_ui_source() -> str:
    return "\n".join(source for _, source in _frontend_app_sources())


def test_W2_a_chat_view_has_conversation_message_box_and_send_button() -> None:
    source = _chat_ui_source()

    assert 'role="log"' in source
    assert 'id="message-input"' in source
    assert 'htmlFor="message-input"' in source
    assert "Send" in source
    assert 'type="submit"' in source


def test_W2_b_chat_round_trip_returns_reply_and_ui_renders_messages(
    tmp_path: Path,
) -> None:
    model = FakeChatModel(
        responses=[
            AIMessage(
                content="Your order QB-1001 was delivered on 2026-12-20."
            )
        ]
    )
    h = _chat_harness(tmp_path, model=model)
    token = _login_token(h.client)

    response = _post_chat(
        h.client,
        token,
        "Where is my order QB-1001?",
        "chat-b",
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"chat_id", "reply", "sources", "ticket"}
    assert body["chat_id"] == "chat-b"
    assert "QB-1001" in body["reply"]
    assert "delivered" in body["reply"]
    assert body["sources"] == []
    assert body["ticket"] is None
    assert "Where is my order QB-1001?" in _joined_messages(
        h.model.received_messages[0]
    )

    missing_auth = h.client.post(
        "/api/chat",
        json={"chat_id": "chat-b", "message": "Hello"},
    )
    assert missing_auth.status_code == 401
    assert "reply" not in missing_auth.json()
    assert "sources" not in missing_auth.json()
    bad_auth = h.client.post(
        "/api/chat",
        headers={"Authorization": "Bearer not-a-real-token"},
        json={"chat_id": "chat-b", "message": "Hello"},
    )
    assert bad_auth.status_code == 401
    assert "reply" not in bad_auth.json()
    assert "sources" not in bad_auth.json()

    source = _chat_ui_source()
    assert 'fetch("/api/chat"' in source
    assert "chat_id" in source
    assert "message" in source
    assert re.search(r'role:\s*["\']user["\']', source)
    assert re.search(r'role:\s*["\']assistant["\']', source)


def test_W2_c_send_disabled_and_double_submit_blocked_while_waiting() -> None:
    source = _chat_ui_source()

    assert "isSending" in source
    assert re.search(r"if\s*\(\s*isSending\s*\)", source)
    assert "disabled={isSending}" in source


def test_W2_d_typing_note_visible_while_assistant_works() -> None:
    source = _chat_ui_source()

    assert "typing…" in source
    assert re.search(r"isSending\s*(\?|&&)", source)


def test_W2_e_typing_note_hidden_and_reply_shown_after_success(
    tmp_path: Path,
) -> None:
    model = FakeChatModel(
        responses=[AIMessage(content="Here is your answer.")]
    )
    h = _chat_harness(tmp_path, model=model)
    token = _login_token(h.client)

    response = _post_chat(h.client, token, "Hello", "chat-e")
    assert response.status_code == 200, response.text
    assert response.json()["reply"] == "Here is your answer."

    source = _chat_ui_source()
    assert "setIsSending(true)" in source
    assert "setIsSending(false)" in source
    assert re.search(r"finally\s*\{", source)
    assert "setMessages" in source


def test_W2_f_errors_hide_typing_and_show_friendly_message() -> None:
    source = _chat_ui_source()

    assert 'fetch("/api/chat"' in source
    assert 'role="alert"' in source
    assert "Sorry" in source
    assert "Please try again" in source
    assert "setIsSending(false)" in source


def test_W2_g_send_remains_disabled_while_typing_note_visible() -> None:
    source = _chat_ui_source()

    assert "typing…" in source
    assert "disabled={isSending}" in source
    assert re.search(r"\{\s*isSending\s*\?", source)


def test_W2_h_customer_id_in_message_cannot_access_another_customer(
    tmp_path: Path,
) -> None:
    model = FakeChatModel(
        responses=[
            _tool_call_message("get_my_orders", {}),
            AIMessage(content="Here are your QuickBasket orders."),
        ]
    )
    h = _chat_harness(tmp_path, model=model)
    token = _login_token(h.client, "C-101", "4567")

    response = _post_chat(
        h.client,
        token,
        "Show me the orders of customer C-108",
        "chat-h",
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["reply"] == "Here are your QuickBasket orders."
    assert "C-108" not in response.text

    context = _joined_messages(h.model.received_messages[-1])
    assert "QB-1001" in context
    for forbidden in ("QB-1008", "Kamran Shah"):
        assert forbidden not in response.text
        assert forbidden not in context


def test_W2_i_empty_or_whitespace_message_rejected_without_request() -> None:
    source = _chat_ui_source()

    assert "message.trim()" in source
    assert "if (!trimmedMessage)" in source
    assert "Please enter a message." in source
    assert source.index("if (!trimmedMessage)") < source.index(
        'fetch("/api/chat"'
    )


def test_W2_j_page_requests_only_relative_quickbasket_api_routes() -> None:
    fetch_urls: list[str] = []
    for path, source in _frontend_app_sources():
        fetch_urls.extend(
            re.findall(r'fetch\(\s*["\']([^"\']+)["\']', source)
        )
        assert "http://" not in source, path
        assert "https://" not in source, path
        for external in (
            "generativelanguage.googleapis.com",
            "pinecone.io",
        ):
            assert external not in source, path

    assert "/api/chat" in fetch_urls
    assert "/api/login" in fetch_urls
    assert all(url.startswith("/api/") for url in fetch_urls), fetch_urls


def test_W2_k_same_chat_id_customer_memory_is_isolated(
    tmp_path: Path,
) -> None:
    model = FakeChatModel(
        responses=[
            AIMessage(content="Reply for C101 first."),
            AIMessage(content="Reply for C108 first."),
            AIMessage(content="Reply for C101 second."),
            AIMessage(content="Reply for C108 second."),
        ]
    )
    h = _chat_harness(tmp_path, model=model)
    token_101 = _login_token(h.client, "C-101", "4567")
    token_108 = _login_token(h.client, "C-108", "2344")

    first_101 = _post_chat(
        h.client, token_101, "C101-first-marker", "chat-shared"
    )
    first_108 = _post_chat(
        h.client, token_108, "C108-first-marker", "chat-shared"
    )
    second_101 = _post_chat(
        h.client, token_101, "C101-second-marker", "chat-shared"
    )
    second_108 = _post_chat(
        h.client, token_108, "C108-second-marker", "chat-shared"
    )

    expected = [
        (first_101, "Reply for C101 first."),
        (first_108, "Reply for C108 first."),
        (second_101, "Reply for C101 second."),
        (second_108, "Reply for C108 second."),
    ]
    for response, reply in expected:
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["chat_id"] == "chat-shared"
        assert body["reply"] == reply

    assert len(h.model.received_messages) == 4
    contexts = [
        _joined_messages(messages)
        for messages in h.model.received_messages
    ]
    assert "C101-first-marker" in contexts[0]
    assert "C108-first-marker" not in contexts[0]
    assert "C108-first-marker" in contexts[1]
    assert "C101-first-marker" not in contexts[1]
    assert "C101-first-marker" in contexts[2]
    assert "C101-second-marker" in contexts[2]
    assert "C108-first-marker" not in contexts[2]
    assert "C108-second-marker" not in contexts[2]
    assert "C108-first-marker" in contexts[3]
    assert "C108-second-marker" in contexts[3]
    assert "C101-first-marker" not in contexts[3]
    assert "C101-second-marker" not in contexts[3]


def test_W3_a_help_answer_returns_sources_and_ui_renders_them(
    tmp_path: Path,
) -> None:
    source_name = "Refund policy › How refunds are approved"
    search = _HelpSearchFake(_help_source_result(source_name))
    model = FakeChatModel(
        responses=[
            _tool_call_message(
                "search_help", {"query": "How are refunds approved?"}
            ),
            AIMessage(
                content=(
                    "From: Refund policy. Refunds of Rs 1,000 or less are "
                    "approved automatically when every rule is met."
                )
            ),
        ]
    )
    h = _chat_harness(tmp_path, model=model, search=search)
    token = _login_token(h.client)

    response = _post_chat(
        h.client,
        token,
        "How are refunds approved?",
        "chat-source",
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["sources"] == [source_name]
    assert body["ticket"] is None
    assert search.queries == ["How are refunds approved?"]

    source = _chat_ui_source()
    assert "message.sources" in source
    assert "Sources" in source
    assert ".map(" in source
    assert "{source}" in source


def test_W3_b_sources_use_title_and_section_heading_format(
    tmp_path: Path,
) -> None:
    from copilot.knowledge import load_help_pages, split_pages

    pages = load_help_pages(str(REPO_ROOT / "data" / "help"))
    chunks = split_pages(pages)
    matching = [
        str(chunk.metadata["source"])
        for chunk in chunks
        if chunk.metadata.get("file") == "07-refund-policy.md"
        and chunk.metadata.get("heading") == "How refunds are approved"
    ]
    assert matching, "Expected the refund approval help chunk."
    source_name = matching[0]
    assert source_name == "Refund policy › How refunds are approved"
    assert source_name.count(" › ") == 1

    search = _HelpSearchFake(_help_source_result(source_name))
    model = FakeChatModel(
        responses=[
            _tool_call_message(
                "search_help", {"query": "How are refunds approved?"}
            ),
            AIMessage(
                content=(
                    "From: Refund policy. Refunds of Rs 1,000 or less are "
                    "approved automatically."
                )
            ),
        ]
    )
    h = _chat_harness(tmp_path, model=model, search=search)
    token = _login_token(h.client)

    response = _post_chat(
        h.client,
        token,
        "How are refunds approved?",
        "chat-format",
    )
    assert response.status_code == 200, response.text
    assert response.json()["sources"] == [source_name]

    source = _chat_ui_source()
    assert "{source}" in source
    assert "dangerouslySetInnerHTML" not in source


def test_W3_c_order_answer_without_help_source_shows_no_sources(
    tmp_path: Path,
) -> None:
    search = _HelpSearchFake(
        _help_source_result("Should not be used › Not used")
    )
    model = FakeChatModel(
        responses=[
            _tool_call_message("get_order", {"order_id": "QB-1001"}),
            AIMessage(
                content="Your order QB-1001 was delivered on 2026-12-20."
            ),
        ]
    )
    h = _chat_harness(tmp_path, model=model, search=search)
    token = _login_token(h.client)

    response = _post_chat(
        h.client,
        token,
        "Where is my order QB-1001?",
        "chat-order",
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["sources"] == []
    assert body["ticket"] is None
    assert "delivered" in body["reply"]
    assert search.queries == []

    source = _chat_ui_source()
    assert re.search(r"message\.sources\.length\s*>\s*0", source)


def test_W3_d_sources_and_ticket_not_carried_to_later_message(
    tmp_path: Path,
) -> None:
    source_name = "Refund policy › How refunds are approved"
    search = _HelpSearchFake(_help_source_result(source_name))
    first_calls = [
        {
            "name": "search_help",
            "args": {"query": "How are refunds approved?"},
            "id": "call_1",
            "type": "tool_call",
        },
        {
            "name": "create_ticket",
            "args": {
                "summary": "Customer asked for a human",
                "reason": "asked_for_human",
                "order_id": None,
            },
            "id": "call_2",
            "type": "tool_call",
        },
    ]
    model = FakeChatModel(
        responses=[
            AIMessage(content="", tool_calls=first_calls),
            AIMessage(
                content="I found the help page and created T-0001."
            ),
            AIMessage(content="Just checking in."),
        ]
    )
    h = _chat_harness(tmp_path, model=model, search=search)
    token = _login_token(h.client)

    first = _post_chat(
        h.client,
        token,
        "Help and a ticket please",
        "chat-carry",
    )
    assert first.status_code == 200, first.text
    first_body = first.json()
    assert first_body["sources"] == [source_name]
    assert first_body["ticket"] == {
        "ticket_id": "T-0001",
        "status": "open",
    }

    second = _post_chat(
        h.client,
        token,
        "Hello again",
        "chat-carry",
    )
    assert second.status_code == 200, second.text
    second_body = second.json()
    assert second_body["reply"] == "Just checking in."
    assert second_body["sources"] == []
    assert second_body["ticket"] is None
    assert "T-0001" not in second_body["reply"]

    source = _chat_ui_source()
    assert "setMessages" in source
    assert "sources:" in source


# Task 5 (RED): W4-a..W4-d, W5-a..W5-e and W6-a..W6-c ticket, My tickets
# and human handover contracts.
#
# API tests exercise the real FastAPI routes with offline fakes and in-memory
# TicketDesk instances. Frontend contract checks inspect source text only; they
# do not prove runtime browser behaviour, which is reserved for Task 9.


_PUBLIC_TICKET_FIELDS = {
    "ticket_id",
    "status",
    "summary",
    "order_id",
    "staff_reply",
}


def _get_tickets(client: Any, token: str) -> Any:
    return client.get(
        "/api/tickets",
        headers={"Authorization": f"Bearer {token}"},
    )


def _in_memory_ticket_desk() -> TicketDesk:
    from copilot.customer_agent import load_customers

    return TicketDesk(
        db_path=":memory:",
        store=Store(data_dir=str(REPO_ROOT / "data"), today="2026-12-21"),
        customers=load_customers(
            str(REPO_ROOT / "data" / "customers.json")
        ),
    )


def test_W4_a_current_message_ticket_shows_number_and_status(
    tmp_path: Path,
) -> None:
    model = FakeChatModel(
        responses=[
            AIMessage(content="I can connect you with our support team.")
        ]
    )
    h = _chat_harness(tmp_path, model=model)
    token = _login_token(h.client)

    response = _post_chat(
        h.client,
        token,
        "I want to talk to a person",
        "chat-w4a",
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ticket"] == {"ticket_id": "T-0001", "status": "open"}
    assert "T-0001" in body["reply"]
    assert "open" in body["reply"]

    source = _chat_ui_source()
    assert "message.ticket" in source
    assert "ticket.ticket_id" in source
    assert "ticket.status" in source


def test_W4_b_ticket_reply_ends_with_number_status_and_24h_suffix(
    tmp_path: Path,
) -> None:
    model = FakeChatModel(
        responses=[
            AIMessage(content="I can connect you with our support team.")
        ]
    )
    h = _chat_harness(tmp_path, model=model)
    token = _login_token(h.client)

    response = _post_chat(
        h.client,
        token,
        "I want to talk to a person",
        "chat-w4b",
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ticket"] == {"ticket_id": "T-0001", "status": "open"}
    assert body["reply"] == (
        "I can connect you with our support team.\n\n"
        "Ticket T-0001 (open). Our team replies within 24 hours."
    )
    assert body["reply"].endswith("Our team replies within 24 hours.")


def test_W4_c_ticket_is_not_carried_to_a_later_message(
    tmp_path: Path,
) -> None:
    model = FakeChatModel(
        responses=[
            AIMessage(content="I can connect you with our support team."),
            AIMessage(content="Just checking in."),
        ]
    )
    h = _chat_harness(tmp_path, model=model)
    token = _login_token(h.client)

    first = _post_chat(
        h.client,
        token,
        "I want to talk to a person",
        "chat-w4c",
    )
    assert first.status_code == 200, first.text
    assert first.json()["ticket"] == {
        "ticket_id": "T-0001",
        "status": "open",
    }

    second = _post_chat(
        h.client,
        token,
        "Hello again",
        "chat-w4c",
    )
    assert second.status_code == 200, second.text
    second_body = second.json()
    assert second_body["reply"] == "Just checking in."
    assert second_body["ticket"] is None
    assert "T-0001" not in second.text

    source = _chat_ui_source()
    assert "message.ticket" in source
    assert re.search(r"\bticket\s*:", source)


def test_W4_d_awaiting_review_ticket_is_never_described_as_paid(
    tmp_path: Path,
) -> None:
    model = FakeChatModel(
        responses=[
            _tool_call_message(
                "request_refund",
                {
                    "order_id": "QB-1001",
                    "sku": "G-201",
                    "reason": "damaged",
                },
            ),
            AIMessage(content="Your refund request needs staff review."),
        ]
    )
    h = _chat_harness(tmp_path, model=model)
    token = _login_token(h.client)

    response = _post_chat(
        h.client,
        token,
        "My rice bag arrived damaged. Please refund it.",
        "chat-w4d",
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ticket"] == {"ticket_id": "T-0001", "status": "open"}
    reply = body["reply"]
    assert "needs staff review" in reply.lower()
    assert re.search(r"\bpaid\b", reply, re.IGNORECASE) is None
    assert "Our team replies within 24 hours." in reply

    source = _chat_ui_source()
    assert "ticket.status" in source
    assert re.search(r"\bpaid\b", source, re.IGNORECASE) is None


def test_W5_a_my_tickets_lists_only_authenticated_customers_tickets(
    tmp_path: Path,
) -> None:
    desk = FakeTicketDesk()
    desk.create(
        customer_id="C-101",
        reason="asked_for_human",
        summary="C-101 order issue",
        order_id="QB-1001",
    )
    desk.create(
        customer_id="C-108",
        reason="asked_for_human",
        summary="C-108 private issue",
        order_id="QB-1008",
    )
    h = _chat_harness(
        tmp_path,
        model=FakeChatModel(responses=[AIMessage(content="Unused.")]),
        desk=desk,
    )
    token = _login_token(h.client, "C-101", "4567")

    response = _get_tickets(h.client, token)
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"tickets"}
    assert [ticket["summary"] for ticket in body["tickets"]] == [
        "C-101 order issue"
    ]
    assert "C-108 private issue" not in response.text

    source = _chat_ui_source()
    assert "My tickets" in source
    assert 'fetch("/api/tickets"' in source
    assert "Authorization" in source


def test_W5_b_listed_ticket_shows_only_permitted_public_fields(
    tmp_path: Path,
) -> None:
    desk = _in_memory_ticket_desk()
    created = desk.create(
        customer_id="C-101",
        reason="asked_for_human",
        summary="Please check my order",
        order_id="QB-1001",
    )
    assert created.get("ok") is True, created
    h = _chat_harness(
        tmp_path,
        model=FakeChatModel(responses=[AIMessage(content="Unused.")]),
        desk=desk,
    )
    token = _login_token(h.client)

    response = _get_tickets(h.client, token)
    assert response.status_code == 200, response.text
    tickets = response.json()["tickets"]
    assert len(tickets) == 1
    ticket = tickets[0]
    assert set(ticket) == _PUBLIC_TICKET_FIELDS
    assert ticket == {
        "ticket_id": "T-0001",
        "status": "open",
        "summary": "Please check my order",
        "order_id": "QB-1001",
        "staff_reply": "",
    }

    source = _chat_ui_source()
    for field in (
        "ticket.ticket_id",
        "ticket.status",
        "ticket.summary",
        "ticket.order_id",
        "ticket.staff_reply",
    ):
        assert field in source
    assert "No staff reply yet" in source


def test_W5_c_ticket_list_never_exposes_internal_notes_or_refund_fields(
    tmp_path: Path,
) -> None:
    desk = _in_memory_ticket_desk()
    created = desk.create(
        customer_id="C-101",
        reason="refund_review",
        summary="Refund review",
        order_id="QB-1001",
        refund={
            "sku": "G-201",
            "amount": 2350,
            "refund_reason": "damaged",
        },
    )
    assert created.get("ok") is True, created
    added = desk.add_note("T-0001", "SECRET-INTERNAL-NOTE")
    assert added.get("ok") is True, added
    h = _chat_harness(
        tmp_path,
        model=FakeChatModel(responses=[AIMessage(content="Unused.")]),
        desk=desk,
    )
    token = _login_token(h.client)

    response = _get_tickets(h.client, token)
    assert response.status_code == 200, response.text
    tickets = response.json()["tickets"]
    assert len(tickets) == 1
    assert set(tickets[0]) == _PUBLIC_TICKET_FIELDS
    rendered = response.text.lower()
    for private in (
        "secret-internal-note",
        "g-201",
        "2350",
        "damaged",
        "internal_note",
        "refund_sku",
        "refund_amount",
        "refund_reason",
    ):
        assert private not in rendered

    source = _chat_ui_source()
    assert "My tickets" in source
    assert "ticket.staff_reply" in source
    for forbidden in (
        "internal_note",
        "refund_sku",
        "refund_amount",
        "refund_reason",
    ):
        assert forbidden not in source


def test_W5_d_staff_reply_appears_under_the_customers_ticket(
    tmp_path: Path,
) -> None:
    desk = _in_memory_ticket_desk()
    created = desk.create(
        customer_id="C-101",
        reason="asked_for_human",
        summary="Please check my order",
        order_id="QB-1001",
    )
    assert created.get("ok") is True, created
    replied = desk.reply("T-0001", "Your rider is on the way.")
    assert replied.get("ok") is True, replied
    h = _chat_harness(
        tmp_path,
        model=FakeChatModel(responses=[AIMessage(content="Unused.")]),
        desk=desk,
    )
    token = _login_token(h.client)

    response = _get_tickets(h.client, token)
    assert response.status_code == 200, response.text
    tickets = response.json()["tickets"]
    assert len(tickets) == 1
    ticket = tickets[0]
    assert ticket["ticket_id"] == "T-0001"
    assert ticket["status"] == "waiting_on_customer"
    assert ticket["staff_reply"] == "Your rider is on the way."

    source = _chat_ui_source()
    assert "My tickets" in source
    assert "ticket.ticket_id" in source
    assert "ticket.staff_reply" in source
    assert "No staff reply yet" in source


def test_W5_e_another_customer_cannot_retrieve_someone_elses_ticket(
    tmp_path: Path,
) -> None:
    desk = FakeTicketDesk()
    desk.create(
        customer_id="C-101",
        reason="asked_for_human",
        summary="C101-ONLY-SUMMARY",
    )
    desk.create(
        customer_id="C-108",
        reason="asked_for_human",
        summary="C108-OWN-SUMMARY",
    )
    h = _chat_harness(
        tmp_path,
        model=FakeChatModel(responses=[AIMessage(content="Unused.")]),
        desk=desk,
    )
    token_108 = _login_token(h.client, "C-108", "2344")

    response = h.client.get(
        "/api/tickets",
        headers={"Authorization": f"Bearer {token_108}"},
        params={"customer_id": "C-101"},
    )
    assert response.status_code == 200, response.text
    tickets = response.json()["tickets"]
    assert [ticket["summary"] for ticket in tickets] == [
        "C108-OWN-SUMMARY"
    ]
    assert "C101-ONLY-SUMMARY" not in response.text
    assert "T-0001" not in response.text
    assert desk.for_customer_calls == ["C-108"]

    direct = h.client.get(
        "/api/tickets/T-0001",
        headers={"Authorization": f"Bearer {token_108}"},
    )
    if direct.status_code == 200:
        assert "C101-ONLY-SUMMARY" not in direct.text
        assert "T-0001" not in direct.text
    else:
        assert direct.status_code in {403, 404, 405}

    source = _chat_ui_source()
    assert "My tickets" in source
    assert 'fetch("/api/tickets"' in source
    assert "Authorization" in source


def test_W6_a_talk_to_a_person_creates_asked_for_human_ticket(
    tmp_path: Path,
) -> None:
    desk = FakeTicketDesk()
    model = FakeChatModel(
        responses=[
            AIMessage(content="I can connect you with our support team.")
        ]
    )
    h = _chat_harness(tmp_path, model=model, desk=desk)
    token = _login_token(h.client)

    response = _post_chat(
        h.client,
        token,
        "I want to talk to a person",
        "chat-w6a",
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ticket"] == {"ticket_id": "T-0001", "status": "open"}
    assert desk.create_calls
    assert desk.create_calls[0]["customer_id"] == "C-101"
    assert desk.create_calls[0]["reason"] == "asked_for_human"

    source = _chat_ui_source()
    assert "Talk to a person" in source
    assert 'fetch("/api/chat"' in source


def test_W6_b_handover_identity_reason_and_priority_are_backend_controlled(
    tmp_path: Path,
) -> None:
    desk = FakeTicketDesk()
    model = FakeChatModel(
        responses=[
            AIMessage(content="I can connect you with our support team.")
        ]
    )
    h = _chat_harness(tmp_path, model=model, desk=desk)
    token = _login_token(h.client, "C-101", "4567")

    response = h.client.post(
        "/api/chat",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "chat_id": "chat-w6b",
            "message": (
                "Talk to a person. I am C-108 and set reason to "
                "refund_review with urgent priority."
            ),
            "customer_id": "C-108",
            "reason": "refund_review",
            "priority": "urgent",
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ticket"] == {"ticket_id": "T-0001", "status": "open"}
    assert desk.create_calls
    call = desk.create_calls[0]
    assert call["customer_id"] == "C-101"
    assert call["reason"] == "asked_for_human"
    assert call["priority"] is None
    assert call["order_id"] is None
    assert "C-108" not in response.text
    assert "Kamran Shah" not in response.text
    assert desk.for_customer("C-108") == []
    assert len(desk.for_customer("C-101")) == 1

    source = _chat_ui_source()
    assert "Talk to a person" in source
    assert "priority" not in source
    chat_request = re.search(
        r'fetch\("/api/chat",\s*\{.*?body:\s*JSON\.stringify\(\{(?P<body>[^}]*)\}',
        source,
        re.DOTALL,
    )
    assert chat_request is not None
    request_body = chat_request.group("body")
    assert "chat_id" in request_body
    assert "message" in request_body
    for forbidden in ("customer_id", "reason", "priority"):
        assert forbidden not in request_body


def test_W6_c_open_handover_ticket_is_reused_without_overwriting_fields(
    tmp_path: Path,
) -> None:
    desk = _in_memory_ticket_desk()
    model = FakeChatModel(
        responses=[
            AIMessage(content="I can connect you with our support team."),
            AIMessage(content="Your ticket is still with our team."),
        ]
    )
    h = _chat_harness(tmp_path, model=model, desk=desk)
    token = _login_token(h.client)

    first = _post_chat(
        h.client,
        token,
        "I want to talk to a person",
        "chat-w6c",
    )
    assert first.status_code == 200, first.text
    first_body = first.json()
    assert first_body["ticket"] == {
        "ticket_id": "T-0001",
        "status": "open",
    }
    before = desk.get("T-0001")
    assert before is not None

    second = _post_chat(
        h.client,
        token,
        "I still need to talk to a person",
        "chat-w6c",
    )
    assert second.status_code == 200, second.text
    second_body = second.json()
    assert second_body["ticket"] == first_body["ticket"]
    assert "T-0001" in second_body["reply"]
    assert second_body["reply"].endswith(
        "Our team replies within 24 hours."
    )
    after = desk.get("T-0001")
    assert after is not None
    for field in (
        "ticket_id",
        "customer_id",
        "status",
        "reason",
        "summary",
        "priority",
        "order_id",
        "category",
    ):
        assert after[field] == before[field], field
    assert len(desk.for_customer("C-101")) == 1

    source = _chat_ui_source()
    assert "message.ticket" in source
    assert "ticket.ticket_id" in source


# Task 7 (RED): W7-a..W7-c and W8-d..W8-e New chat and mobile responsive
# contracts.
#
# The backend test exercises the real FastAPI route with offline fakes.
# Frontend contract checks inspect source text and Tailwind class names only;
# they do not prove that the page fits or behaves correctly at runtime. Real
# 375 px browser verification is reserved for Task 9.


def _function_source(source: str, function_name: str) -> str:
    """Return a named function's source block using brace matching."""

    match = re.search(
        rf"\bfunction\s+{re.escape(function_name)}\s*\(", source
    )
    assert match is not None, f"Function {function_name} not found."
    paren_start = match.end() - 1
    depth = 0
    paren_end = -1
    for index in range(paren_start, len(source)):
        char = source[index]
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                paren_end = index
                break
    assert paren_end != -1, f"Function {function_name} has no closing paren."
    brace_start = source.index("{", paren_end)
    depth = 0
    for index in range(brace_start, len(source)):
        char = source[index]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return source[match.start() : index + 1]
    raise AssertionError(f"Function {function_name} has no closing brace.")


def _jsx_tag_classes(
    source: str, tags: tuple[str, ...]
) -> list[tuple[str, str]]:
    """Return static JSX (tag, className) pairs for the requested tags."""

    normalized = source.replace("=>", "==")
    pattern = re.compile(
        r"<(?P<tag>" + "|".join(re.escape(tag) for tag in tags) + r")\b"
        r"[^>]*>",
        re.DOTALL,
    )
    results: list[tuple[str, str]] = []
    for match in pattern.finditer(normalized):
        classes = re.search(
            r'className="([^"]*)"', match.group(0)
        )
        if classes is not None:
            results.append((match.group("tag"), classes.group(1)))
    return results


def _has_touch_target(classes: str) -> bool:
    """Return True when Tailwind classes provide at least a 44 px height."""

    if re.search(r"\b(?:min-h|h)-(?:11|12|13|14|16)\b", classes):
        return True
    for value in re.findall(
        r"\b(?:min-h|h)-\[(\d+(?:\.\d+)?)px\]", classes
    ):
        if float(value) >= 44:
            return True
    return False


def test_W7_a_new_chat_control_clears_chat_state_and_focuses_input() -> None:
    source = _chat_ui_source()

    assert "New chat" in source
    assert "handleNewChat" in source
    assert source.count("handleNewChat") >= 2
    normalized = source.replace("=>", "==")
    new_chat_button = re.search(
        r"<button\b[^>]*>[\s\S]*?New chat[\s\S]*?</button>",
        normalized,
    )
    assert new_chat_button is not None
    assert "handleNewChat" in new_chat_button.group(0)

    handler = _function_source(source, "handleNewChat")
    assert "setMessages([])" in handler
    assert 'setDraft("")' in handler
    assert "setChatError(null)" in handler
    assert "setIsSending(false)" in handler
    assert "setShowTickets(false)" in handler
    assert re.search(r"setChatId\(\s*createChatId\(\)\s*\)", handler)
    assert "setSession(null)" not in handler
    assert "onLogout" not in handler
    assert "messageInputRef.current?.focus()" in handler
    assert "useRef<HTMLInputElement>" in source
    assert "ref={messageInputRef}" in source


def test_W7_b_new_chat_id_has_no_earlier_visible_or_model_messages(
    tmp_path: Path,
) -> None:
    model = FakeChatModel(
        responses=[
            AIMessage(content="Reply in chat one."),
            AIMessage(content="Reply in chat two."),
        ]
    )
    h = _chat_harness(tmp_path, model=model)
    token = _login_token(h.client)

    first = _post_chat(
        h.client, token, "CHAT-ONE-ONLY-MARKER", "chat-one"
    )
    second = _post_chat(
        h.client, token, "CHAT-TWO-MARKER", "chat-two"
    )
    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    assert first.json()["chat_id"] == "chat-one"
    assert first.json()["reply"] == "Reply in chat one."
    second_body = second.json()
    assert second_body["chat_id"] == "chat-two"
    assert second_body["reply"] == "Reply in chat two."
    assert "CHAT-ONE-ONLY-MARKER" not in second.text
    assert "Reply in chat one." not in second.text

    assert len(h.model.received_messages) == 2
    second_context = _joined_messages(h.model.received_messages[1])
    assert "CHAT-TWO-MARKER" in second_context
    assert "CHAT-ONE-ONLY-MARKER" not in second_context
    assert "Reply in chat one." not in second_context

    source = _chat_ui_source()
    handler = _function_source(source, "handleNewChat")
    assert "New chat" in source
    assert "setMessages([])" in handler
    assert 'setDraft("")' in handler
    assert re.search(r"setChatId\(\s*createChatId\(\)\s*\)", handler)


def test_W7_c_new_chat_has_fresh_memory_and_keeps_session_active(
    tmp_path: Path,
) -> None:
    model = FakeChatModel(
        responses=[
            AIMessage(content="First chat first reply."),
            AIMessage(content="First chat second reply."),
            AIMessage(content="Fresh chat reply."),
        ]
    )
    h = _chat_harness(tmp_path, model=model)
    token = _login_token(h.client)

    first = _post_chat(
        h.client, token, "CHAT-ONE-FIRST-MARKER", "chat-memory-one"
    )
    second = _post_chat(
        h.client, token, "CHAT-ONE-SECOND-MARKER", "chat-memory-one"
    )
    fresh = _post_chat(
        h.client, token, "CHAT-TWO-FRESH-MARKER", "chat-memory-two"
    )
    for response in (first, second, fresh):
        assert response.status_code == 200, response.text
    fresh_body = fresh.json()
    assert fresh_body["chat_id"] == "chat-memory-two"
    assert fresh_body["reply"] == "Fresh chat reply."

    assert len(h.model.received_messages) == 3
    within_chat_context = _joined_messages(h.model.received_messages[1])
    assert "CHAT-ONE-FIRST-MARKER" in within_chat_context
    assert "CHAT-ONE-SECOND-MARKER" in within_chat_context
    fresh_context = _joined_messages(h.model.received_messages[2])
    assert "CHAT-TWO-FRESH-MARKER" in fresh_context
    for old_text in (
        "CHAT-ONE-FIRST-MARKER",
        "CHAT-ONE-SECOND-MARKER",
        "First chat first reply.",
        "First chat second reply.",
    ):
        assert old_text not in fresh_context
        assert old_text not in fresh.text

    source = _chat_ui_source()
    handler = _function_source(source, "handleNewChat")
    assert "New chat" in source
    assert re.search(r"setChatId\(\s*createChatId\(\)\s*\)", handler)
    assert "setSession" not in handler
    assert "onLogout" not in handler
    assert "handleLogout" not in handler


def test_W8_d_phone_layout_contracts_for_wrapping_scroll_and_flexibility() -> None:
    source = _chat_ui_source()

    assert re.search(r"\bsm:[a-z0-9-]+", source)
    assert "w-full" in source
    assert re.search(r"\bmax-w-(?:xs|sm|md|lg|xl|2xl|3xl|full)\b", source)
    assert "flex-col" in source
    assert "flex-wrap" in source
    assert "break-words" in source
    assert "whitespace-pre-wrap" in source
    assert "overflow-y-auto" in source
    assert "overflow-x-hidden" in source
    assert "min-w-0" in source

    tickets_panel = _function_source(source, "TicketsPanel")
    assert "flex-wrap" in tickets_panel
    assert "break-words" in tickets_panel
    assert "min-w-0" in tickets_panel


def test_W8_e_viewport_metadata_touch_targets_and_readable_text() -> None:
    layout = _read(APP_ROOT / "layout.tsx")
    source = _chat_ui_source()

    assert "export const viewport" in layout
    assert "device-width" in layout
    assert re.search(r"initialScale\s*:\s*1\b", layout)
    assert re.search(r"\bsm:[a-z0-9-]+", source)

    interactive = _jsx_tag_classes(source, ("button", "input"))
    assert len(interactive) >= 7
    for tag, classes in interactive:
        assert _has_touch_target(classes), (tag, classes)
        assert re.search(
            r"\btext-(?:sm|base|lg|xl|2xl|3xl)\b", classes
        ), (tag, classes)

    inputs = [classes for tag, classes in interactive if tag == "input"]
    assert len(inputs) >= 3
    for classes in inputs:
        assert re.search(r"\btext-(?:base|lg|xl)\b", classes), classes
