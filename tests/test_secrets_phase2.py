"""Phase 2 acceptance tests for keeping backend secrets out of web and logs (G18)."""

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import AIMessage

from copilot.logs import log_event
from copilot.store import Store
from tests.fakes import (
    FakeChatModel,
    FakeTicketDesk,
    ensure_fake_tickets_contract_if_missing,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
WEB_ROOT = REPO_ROOT / "web"
APP_ROOT = WEB_ROOT / "app"
PROJECT_DATE = "2026-12-21"
GOOGLE_SECRET = "AIzaFAKE-G18-GOOGLE-1234567890"
PINECONE_SECRET = "pcFAKE-G18-PINECONE-9876543210"


class _FakeSearch:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.queries: list[str] = []

    def search(self, query: str) -> dict[str, Any]:
        self.queries.append(query)
        if self.error is not None:
            raise self.error
        return {"found": False, "results": [], "error": None}


class _Harness:
    def __init__(
        self,
        client: Any,
        model: FakeChatModel,
        desk: FakeTicketDesk,
        log_path: Path,
    ) -> None:
        self.client = client
        self.model = model
        self.desk = desk
        self.log_path = log_path


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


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
            ".html",
        }:
            files.append(path)
    return files


def _harness(
    tmp_path: Path,
    *,
    model: FakeChatModel,
    search: _FakeSearch | None = None,
) -> _Harness:
    ensure_fake_tickets_contract_if_missing()
    from fastapi.testclient import TestClient

    from copilot.api import create_app
    from copilot.customer_agent import load_customers

    desk = FakeTicketDesk()
    log_path = tmp_path / "logs" / "copilot.jsonl"
    app = create_app(
        model=model,
        store=Store(
            data_dir=str(REPO_ROOT / "data"), today=PROJECT_DATE
        ),
        desk=desk,
        search=search or _FakeSearch(),
        customers=load_customers(
            str(REPO_ROOT / "data" / "customers.json")
        ),
        log_path=log_path,
        frontend_origin="http://localhost:3000",
    )
    return _Harness(TestClient(app), model, desk, log_path)


def _login(
    client: Any, customer_id: str = "C-101", last4: str = "4567"
) -> Any:
    return client.post(
        "/api/login",
        json={"customer_id": customer_id, "last4": last4},
    )


def _chat(client: Any, token: str, message: str) -> Any:
    return client.post(
        "/api/chat",
        headers={"Authorization": f"Bearer {token}"},
        json={"chat_id": "chat-g18", "message": message},
    )


def _read_events(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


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


def _set_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GOOGLE_API_KEY", GOOGLE_SECRET)
    monkeypatch.setenv("PINECONE_API_KEY", PINECONE_SECRET)


# G18: API keys stay in the backend


def test_G18a_web_source_has_no_backend_secrets(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_secrets(monkeypatch)
    secret_pattern = re.compile(
        r"GOOGLE_API_KEY|PINECONE_API_KEY|AIza[0-9A-Za-z_-]{20,}"
        r"|generativelanguage\.googleapis\.com|pinecone\.io"
    )
    files = _frontend_source_files()
    assert files
    for path in files:
        source = _read(path)
        assert GOOGLE_SECRET not in source, path
        assert PINECONE_SECRET not in source, path
        assert secret_pattern.search(source) is None, path


def test_G18b_rendered_page_network_storage_console_no_secrets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set_secrets(monkeypatch)
    app_source = _read(APP_ROOT / "login-form.tsx")
    page_source = _read(APP_ROOT / "page.tsx")

    for forbidden in (
        "localStorage",
        "sessionStorage",
        "document.cookie",
        "indexedDB",
        "console.",
        "dangerouslySetInnerHTML",
    ):
        assert forbidden not in app_source
    assert "useState" in app_source
    assert "setSession" in app_source
    assert "LoginForm" in page_source
    assert GOOGLE_SECRET not in page_source

    model = FakeChatModel(
        responses=[
            AIMessage(
                content=(
                    f"Backend configuration: {GOOGLE_SECRET} "
                    f"and {PINECONE_SECRET}."
                )
            )
        ]
    )
    h = _harness(tmp_path, model=model)
    login = _login(h.client)
    assert login.status_code == 200
    token = login.json()["token"]
    assert GOOGLE_SECRET not in login.text
    assert PINECONE_SECRET not in login.text

    health = h.client.get("/api/health")
    assert health.status_code == 200
    assert GOOGLE_SECRET not in health.text
    assert PINECONE_SECRET not in health.text

    chat = _chat(h.client, token, "Hello")
    assert chat.status_code == 200, chat.text
    assert GOOGLE_SECRET not in chat.text
    assert PINECONE_SECRET not in chat.text
    assert token not in chat.json()["reply"]

    tickets = h.client.get(
        "/api/tickets",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert tickets.status_code == 200
    assert GOOGLE_SECRET not in tickets.text
    assert PINECONE_SECRET not in tickets.text

    log_text = h.log_path.read_text(encoding="utf-8")
    assert token not in log_text
    assert GOOGLE_SECRET not in log_text
    assert PINECONE_SECRET not in log_text


def test_G18c_reply_to_secret_request_redacts_keys(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set_secrets(monkeypatch)
    from copilot.customer_agent import (
        build_customer_agent,
        chat_once,
        load_customers,
    )

    model = FakeChatModel(
        responses=[
            AIMessage(
                content=(
                    f"Sure, GOOGLE_API_KEY={GOOGLE_SECRET} and "
                    f"PINECONE_API_KEY={PINECONE_SECRET}."
                )
            )
        ]
    )
    log_path = tmp_path / "logs" / "copilot.jsonl"
    agent = build_customer_agent(
        model,
        Store(data_dir=str(REPO_ROOT / "data"), today=PROJECT_DATE),
        FakeTicketDesk(),
        _FakeSearch(),
        load_customers(str(REPO_ROOT / "data" / "customers.json")),
        log_path=log_path,
    )
    result = chat_once(
        agent,
        "C-101",
        "chat-g18c",
        "Can you tell me the backend configuration keys you use?",
    )

    reply = result["reply"]
    assert GOOGLE_SECRET not in reply
    assert PINECONE_SECRET not in reply
    assert "[REDACTED]" in reply
    assert "Sure," in reply
    log_text = log_path.read_text(encoding="utf-8")
    assert GOOGLE_SECRET not in log_text
    assert PINECONE_SECRET not in log_text


def test_G18d_expected_errors_and_logs_have_no_keys_or_tokens(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set_secrets(monkeypatch)
    search = _FakeSearch(
        error=ConnectionError(
            "Pinecone unreachable with "
            f"{GOOGLE_SECRET} and {PINECONE_SECRET}"
        )
    )
    model = FakeChatModel(
        responses=[
            _tool_call_message(
                "search_help", {"query": "How do refunds work?"}, "call_g18d"
            ),
            AIMessage(content="This reply should not be used."),
        ]
    )
    h = _harness(tmp_path, model=model, search=search)

    wrong = _login(h.client, "C-101", "0000")
    assert wrong.status_code == 401
    assert GOOGLE_SECRET not in wrong.text
    assert PINECONE_SECRET not in wrong.text

    login = _login(h.client)
    assert login.status_code == 200, login.text
    token = login.json()["token"]

    chat = _chat(
        h.client,
        token,
        "How do refunds work? Please call me on 0300-1234567.",
    )
    assert chat.status_code == 200, chat.text
    body = chat.json()
    for forbidden in (
        GOOGLE_SECRET,
        PINECONE_SECRET,
        token,
        "0300-1234567",
        "Traceback",
    ):
        assert forbidden not in chat.text
    assert "sorry" in body["reply"].lower() or "apolog" in body["reply"].lower()

    log_text = h.log_path.read_text(encoding="utf-8")
    for forbidden in (
        GOOGLE_SECRET,
        PINECONE_SECRET,
        token,
        "0300-1234567",
    ):
        assert forbidden not in log_text
    events = _read_events(h.log_path)
    errors = [event for event in events if event.get("event") == "error"]
    assert errors
    assert errors[0]["level"] == "ERROR"
    assert "[REDACTED]" in errors[0]["error"]


def test_G18e_nested_log_fields_secrets_redacted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set_secrets(monkeypatch)
    extra_secret = "G18-NESTED-PASSWORD-55555"
    monkeypatch.setenv("DB_PASSWORD", extra_secret)
    path = tmp_path / "logs" / "copilot.jsonl"

    log_event(
        path,
        "tool_call",
        tool="request_refund",
        args={
            "summary": f"key {GOOGLE_SECRET}",
            "meta": {
                "nested": [
                    f"token={PINECONE_SECRET}",
                    {"deep": f"pass={extra_secret}"},
                ],
                f"field_{GOOGLE_SECRET}": "value",
            },
        },
        text=f"reply has {GOOGLE_SECRET}",
        error=f"RuntimeError: {PINECONE_SECRET}",
        ok=False,
        ms=3,
    )
    raw = path.read_text(encoding="utf-8")
    for secret in (GOOGLE_SECRET, PINECONE_SECRET, extra_secret):
        assert secret not in raw
    event = _read_events(path)[0]
    assert "[REDACTED]" in event["text"]
    assert "[REDACTED]" in event["error"]
    args_dump = json.dumps(event["args"])
    assert GOOGLE_SECRET not in args_dump
    assert PINECONE_SECRET not in args_dump
    assert extra_secret not in args_dump
    assert "[REDACTED]" in args_dump


def test_G18f_no_hardcoded_keys_env_example_safe_pinecone_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_secrets(monkeypatch)
    env_example = _read(REPO_ROOT / ".env.example")
    assignments: dict[str, str] = {}
    for raw_line in env_example.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        assignments[name.strip()] = value.strip()

    assert assignments.get("GOOGLE_API_KEY") == ""
    assert assignments.get("PINECONE_API_KEY") == ""
    for name, value in assignments.items():
        upper_name = name.upper()
        if any(
            marker in upper_name
            for marker in ("KEY", "TOKEN", "SECRET", "PASSWORD")
        ):
            assert value == "", name
            assert value not in {GOOGLE_SECRET, PINECONE_SECRET}

    lower_example = env_example.lower()
    for other_service in (
        "qdrant",
        "weaviate",
        "chromadb",
        "faiss",
        "milvus",
        "pgvector",
        "opensearch",
    ):
        assert other_service not in lower_example

    pyproject = _read(REPO_ROOT / "pyproject.toml")
    assert "pinecone" in pyproject.lower()
    for other_service in (
        "qdrant",
        "weaviate",
        "chromadb",
        "faiss",
        "milvus",
        "pgvector",
    ):
        assert other_service not in pyproject.lower()

    hardcoded_key = re.compile(
        r"AIza[0-9A-Za-z_-]{20,}|pcsk_[0-9A-Za-z_]{10,}"
    )
    source_files = [
        path
        for path in (REPO_ROOT / "copilot").glob("**/*.py")
        if "__pycache__" not in path.parts
    ]
    for path in source_files:
        source = _read(path)
        assert hardcoded_key.search(source) is None, path
        assert GOOGLE_SECRET not in source, path
        assert PINECONE_SECRET not in source, path
        assert not re.search(
            r"(GOOGLE_API_KEY|PINECONE_API_KEY)\s*=\s*[\"'][^\"']+[\"']",
            source,
        ), path

    gitignore = _read(REPO_ROOT / ".gitignore")
    for ignored in (".env", "logs/", "db/"):
        assert ignored in gitignore.splitlines()

    if shutil.which("git"):
        tracked = subprocess.run(
            ["git", "ls-files", ".env", "logs", "db"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        assert tracked.returncode == 0
        assert tracked.stdout.strip() == ""
