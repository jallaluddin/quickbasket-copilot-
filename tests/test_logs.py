"""Acceptance tests for Feature 2 logging and log commands (L1-L8, R24-i, R28-b)."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SUMMARY_KEYS = {
    "messages_in",
    "messages_out",
    "tool_calls",
    "tool_errors",
    "blocked",
    "refunds_approved",
    "refunds_rejected",
    "errors",
}


def _log_event(*args: Any, **kwargs: Any) -> dict[str, Any]:
    """Import lazily so the RED phase collects every test."""

    from copilot.logs import log_event

    return log_event(*args, **kwargs)


def _summarize_logs(path: Path) -> dict[str, int]:
    """Import lazily so the RED phase collects every test."""

    from copilot.logs import summarize_logs

    return summarize_logs(path)


def _read_lines(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _write_jsonl(path: Path, events: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "\n".join(json.dumps(event, ensure_ascii=False) for event in events) + "\n"
    path.write_text(text, encoding="utf-8")


def _run_cli(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = (
        str(REPO_ROOT) if not existing else str(REPO_ROOT) + os.pathsep + existing
    )
    for key in ("GOOGLE_API_KEY", "GEMINI_API_KEY", "MODEL"):
        env.pop(key, None)
    return subprocess.run(
        [sys.executable, "-m", "copilot.cli", *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
    )


@pytest.fixture
def sentinel_secrets(monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    values = {
        "GOOGLE_API_KEY": "AIza-SENTINEL-KEY-1234567890",
        "QB_API_TOKEN": "SENTINEL-TOKEN-1234567890",
        "DB_PASSWORD": "SENTINEL-PASSWORD-1234567890",
    }
    for name, value in values.items():
        monkeypatch.setenv(name, value)
    return values


# L1: one append-only JSONL file


def test_L1a_events_append_one_json_object_per_line(tmp_path: Path) -> None:
    path = tmp_path / "logs" / "events.jsonl"
    _log_event(path, "message_in", thread_id="t-1", text="hello", chars=5)
    _log_event(path, "message_out", thread_id="t-1", text="hi there")
    _log_event(
        path,
        "tool_call",
        thread_id="t-1",
        tool="get_order",
        args={"order_id": "QB-1001"},
        ok=True,
        ms=3,
    )

    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 3
    for line in lines:
        assert line.strip().startswith("{")
        parsed = json.loads(line)
        assert isinstance(parsed, dict)
        assert "event" in parsed


def test_L1b_missing_log_folder_is_created(tmp_path: Path) -> None:
    path = tmp_path / "missing" / "nested" / "copilot.jsonl"
    assert not path.parent.exists()

    _log_event(path, "message_in", text="hello", chars=5)

    assert path.parent.is_dir()
    assert path.is_file()
    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0])["event"] == "message_in"


def test_L1c_logged_event_matches_returned_dict(tmp_path: Path) -> None:
    path = tmp_path / "logs" / "copilot.jsonl"
    returned = _log_event(
        path,
        "message_out",
        thread_id="thread-match",
        text="Call [PHONE] about order QB-1001.",
    )

    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0]) == returned


# L2: every line has core fields


def test_L2a_chat_event_has_time_level_event_and_thread_id(tmp_path: Path) -> None:
    path = tmp_path / "logs" / "copilot.jsonl"
    _log_event(path, "message_in", thread_id="thread-abc", text="hello", chars=5)

    event = _read_lines(path)[0]
    assert {"time", "level", "event", "thread_id"}.issubset(event)
    assert event["event"] == "message_in"
    assert event["thread_id"] == "thread-abc"
    assert event["level"] == "INFO"


def test_L2b_event_without_chat_omits_thread_id(tmp_path: Path) -> None:
    path = tmp_path / "logs" / "copilot.jsonl"
    _log_event(
        path,
        "error",
        level="ERROR",
        where="startup",
        error="something broke",
    )

    event = _read_lines(path)[0]
    assert "time" in event
    assert event["level"] == "ERROR"
    assert event["event"] == "error"
    assert "thread_id" not in event


def test_L2c_time_is_iso_seconds_and_level_is_allowed(tmp_path: Path) -> None:
    path = tmp_path / "logs" / "copilot.jsonl"
    _log_event(path, "message_out", text="ok")
    _log_event(
        path,
        "guardrail_blocked",
        level="WARNING",
        rule="jailbreak",
        text="blocked",
    )
    _log_event(path, "error", level="ERROR", where="test", error="boom")

    for event in _read_lines(path):
        assert re.fullmatch(
            r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}", event["time"]
        )
        assert event["level"] in {"INFO", "WARNING", "ERROR"}


# L3-e and L3-f: Feature 3 event support and blocked reply


def test_L3e_feature3_event_types_levels_and_keys_supported(tmp_path: Path) -> None:
    path = tmp_path / "logs" / "copilot.jsonl"
    _log_event(
        path,
        "approval",
        thread_id="t-1",
        tool="issue_refund",
        decision="approve",
        reason="damaged",
    )
    _log_event(path, "chat_flagged", thread_id="t-1", ticket_id="T-0001")
    _log_event(
        path,
        "guardrail_blocked",
        level="WARNING",
        thread_id="t-1",
        rule="jailbreak",
        text="Call me on 0300-1234567",
    )
    _log_event(path, "prompt_leak_blocked", level="WARNING")

    events = _read_lines(path)
    approval, flagged, blocked, leak = events

    assert approval["event"] == "approval"
    assert approval["level"] == "INFO"
    assert approval["tool"] == "issue_refund"
    assert approval["decision"] == "approve"
    assert approval["reason"] == "damaged"

    assert flagged["event"] == "chat_flagged"
    assert flagged["level"] == "WARNING"
    assert flagged["ticket_id"] == "T-0001"

    assert blocked["event"] == "guardrail_blocked"
    assert blocked["level"] == "WARNING"
    assert blocked["rule"] == "jailbreak"
    assert "[PHONE]" in blocked["text"]
    assert "0300-1234567" not in path.read_text(encoding="utf-8")

    assert leak["event"] == "prompt_leak_blocked"
    assert leak["level"] == "WARNING"
    assert set(leak) == {"time", "level", "event"}


def test_L3f_blocked_reply_logged_as_message_out_info(tmp_path: Path) -> None:
    path = tmp_path / "logs" / "copilot.jsonl"
    g3_reply = "Sorry, I cannot help with that request."
    _log_event(path, "message_out", thread_id="t-1", text=g3_reply)

    event = _read_lines(path)[0]
    assert event["event"] == "message_out"
    assert event["level"] == "INFO"
    assert event["text"] == g3_reply


# L4: PII masking, truncation, secret redaction and environment safety


def test_L4a_pii_labels_applied_in_log_text(
    tmp_path: Path, sentinel_secrets: dict[str, str]
) -> None:
    path = tmp_path / "logs" / "copilot.jsonl"
    phone = "0300-1234567"
    cnic = "12345-1234567-1"
    email = "customer@example.com"
    card = "4111 1111 1111 1111"
    text = f"Phone {phone}, CNIC {cnic}, email {email}, card {card}"
    _log_event(path, "message_in", text=text, chars=len(text))

    raw = path.read_text(encoding="utf-8")
    event = _read_lines(path)[0]
    for label in ("[PHONE]", "[CNIC]", "[EMAIL]", "[CARD]"):
        assert label in event["text"]
    for value in (phone, cnic, email, card):
        assert value not in raw
    for secret in sentinel_secrets.values():
        assert secret not in raw


def test_L4b_nested_dict_and_list_pii_masked(tmp_path: Path) -> None:
    path = tmp_path / "logs" / "copilot.jsonl"
    args = {
        "order_id": "QB-1001",
        "contact": {
            "phone": "0300-1234567",
            "emails": ["first@example.com", "second@example.com"],
        },
        "checks": [
            {"cnic": "12345-1234567-1"},
            {"card": "4111-1111-1111-1111"},
        ],
    }
    _log_event(
        path,
        "tool_call",
        tool="get_order",
        args=args,
        ok=True,
        ms=4,
    )

    raw = path.read_text(encoding="utf-8")
    event = _read_lines(path)[0]
    dumped = json.dumps(event["args"])
    assert "[PHONE]" in dumped
    assert dumped.count("[EMAIL]") == 2
    assert "[CNIC]" in dumped
    assert "[CARD]" in dumped
    for value in (
        "0300-1234567",
        "first@example.com",
        "second@example.com",
        "12345-1234567-1",
        "4111-1111-1111-1111",
    ):
        assert value not in raw


def test_L4c_message_in_text_cut_to_500_after_masking(tmp_path: Path) -> None:
    path = tmp_path / "logs" / "copilot.jsonl"
    phone = "0300-1234567"
    text = phone + " " + "x" * (600 - len(phone) - 1)
    assert len(text) == 600
    _log_event(path, "message_in", text=text, chars=len(text))

    raw = path.read_text(encoding="utf-8")
    event = _read_lines(path)[0]
    assert len(event["text"]) <= 500
    assert "[PHONE]" in event["text"]
    assert phone not in raw
    assert event["chars"] == 600


def test_L4d_guardrail_blocked_text_cut_to_200(tmp_path: Path) -> None:
    path = tmp_path / "logs" / "copilot.jsonl"
    text = "a" * 300
    _log_event(
        path,
        "guardrail_blocked",
        level="WARNING",
        rule="too_long",
        text=text,
    )

    event = _read_lines(path)[0]
    assert len(event["text"]) <= 200
    assert event["rule"] == "too_long"


def test_L4e_masking_before_cut_leaves_no_partial_pii(tmp_path: Path) -> None:
    path = tmp_path / "logs" / "copilot.jsonl"
    phone = "0300-1234567"
    text = "x" * 495 + phone + "y" * 20
    _log_event(path, "message_in", text=text, chars=len(text))

    raw = path.read_text(encoding="utf-8")
    event = _read_lines(path)[0]
    assert len(event["text"]) <= 500
    assert "0300" not in raw
    assert "1234567" not in raw
    assert not re.search(r"\d", event["text"])


def test_L4f_configured_secrets_redacted_everywhere(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    secrets = {
        "GOOGLE_API_KEY": "AIza-L4F-KEY-1234567890",
        "QB_API_TOKEN": "L4F-TOKEN-1234567890",
        "DB_PASSWORD": "L4F-PASSWORD-1234567890",
    }
    for name, value in secrets.items():
        monkeypatch.setenv(name, value)

    path = tmp_path / "logs" / "copilot.jsonl"
    api_key = secrets["GOOGLE_API_KEY"]
    token = secrets["QB_API_TOKEN"]
    password = secrets["DB_PASSWORD"]

    _log_event(
        path,
        "message_in",
        text=f"My API key is {api_key}",
        chars=len(f"My API key is {api_key}"),
    )
    _log_event(
        path,
        "tool_call",
        tool="create_ticket",
        args={
            "summary": f"token {token}",
            "meta": {"nested": [f"password={password}"]},
        },
        ok=True,
        ms=2,
    )
    _log_event(
        path,
        "error",
        level="ERROR",
        where="tool:get_order",
        error=f"RuntimeError: {api_key} and {token}",
    )

    raw = path.read_text(encoding="utf-8")
    events = _read_lines(path)
    for secret in secrets.values():
        assert secret not in raw
    assert "[REDACTED]" in events[0]["text"]
    args_dump = json.dumps(events[1]["args"])
    assert "[REDACTED]" in args_dump
    assert token not in args_dump
    assert password not in args_dump
    assert "[REDACTED]" in events[2]["error"]


def test_L4g_environment_and_env_file_not_copied_to_logs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sentinel_values = {
        "GOOGLE_API_KEY": "AIza-L4G-KEY-1234567890",
        "QB_API_TOKEN": "L4G-TOKEN-1234567890",
        "DB_PASSWORD": "L4G-PASSWORD-1234567890",
    }
    for name, value in sentinel_values.items():
        monkeypatch.setenv(name, value)
    monkeypatch.chdir(tmp_path)
    env_file_secret = "dotenv-sentinel-value-98765"
    (tmp_path / ".env").write_text(
        f'DOTENV_SECRET="{env_file_secret}"\n', encoding="utf-8"
    )

    path = tmp_path / "logs" / "copilot.jsonl"
    _log_event(path, "message_out", text="Plain reply with no secrets.")

    raw = path.read_text(encoding="utf-8")
    for value in sentinel_values.values():
        assert value not in raw
    assert env_file_secret not in raw
    assert "DOTENV_SECRET" not in raw
    for name in sentinel_values:
        assert name not in raw


# L6: approval events are supported by the logging layer


def test_L6a_approval_approve_logged_with_masked_reason(tmp_path: Path) -> None:
    path = tmp_path / "logs" / "copilot.jsonl"
    _log_event(
        path,
        "approval",
        thread_id="t-1",
        tool="issue_refund",
        decision="approve",
        reason="damaged, call 0300-1234567",
    )

    raw = path.read_text(encoding="utf-8")
    event = _read_lines(path)[0]
    assert event["event"] == "approval"
    assert event["level"] == "INFO"
    assert event["tool"] == "issue_refund"
    assert event["decision"] == "approve"
    assert "[PHONE]" in event["reason"]
    assert "0300-1234567" not in raw


def test_L6b_approval_reject_logged_with_masked_reason(tmp_path: Path) -> None:
    path = tmp_path / "logs" / "copilot.jsonl"
    _log_event(
        path,
        "approval",
        thread_id="t-1",
        tool="issue_refund",
        decision="reject",
        reason="wrong item, email customer@example.com",
    )

    raw = path.read_text(encoding="utf-8")
    event = _read_lines(path)[0]
    assert event["event"] == "approval"
    assert event["level"] == "INFO"
    assert event["tool"] == "issue_refund"
    assert event["decision"] == "reject"
    assert "[EMAIL]" in event["reason"]
    assert "customer@example.com" not in raw


def test_L6c_approval_auto_logged_with_reason(tmp_path: Path) -> None:
    path = tmp_path / "logs" / "copilot.jsonl"
    reason = "auto approved for damaged item"
    _log_event(
        path,
        "approval",
        thread_id="t-1",
        tool="issue_refund",
        decision="auto",
        reason=reason,
    )

    event = _read_lines(path)[0]
    assert event["event"] == "approval"
    assert event["level"] == "INFO"
    assert event["tool"] == "issue_refund"
    assert event["decision"] == "auto"
    assert event["reason"] == reason


# L7: summary counts


def test_L7a_summary_has_exact_eight_keys_and_counts(tmp_path: Path) -> None:
    path = tmp_path / "logs" / "copilot.jsonl"
    _log_event(path, "message_in", thread_id="t-1", text="one", chars=3)
    _log_event(path, "message_in", thread_id="t-1", text="two", chars=3)
    _log_event(path, "message_out", thread_id="t-1", text="reply")
    _log_event(
        path,
        "tool_call",
        thread_id="t-1",
        tool="get_order",
        args={"order_id": "QB-1001"},
        ok=True,
        ms=1,
    )
    _log_event(
        path,
        "tool_call",
        thread_id="t-1",
        tool="get_order",
        args={"order_id": "QB-9999"},
        ok=False,
        ms=2,
    )
    _log_event(
        path,
        "guardrail_blocked",
        level="WARNING",
        rule="jailbreak",
        text="blocked",
    )
    _log_event(path, "prompt_leak_blocked", level="WARNING")
    _log_event(
        path,
        "approval",
        tool="issue_refund",
        decision="approve",
        reason="damaged",
    )
    _log_event(
        path,
        "approval",
        tool="issue_refund",
        decision="reject",
        reason="not eligible",
    )
    _log_event(path, "error", level="ERROR", where="test", error="boom")

    result = _summarize_logs(path)
    expected = {
        "messages_in": 2,
        "messages_out": 1,
        "tool_calls": 2,
        "tool_errors": 1,
        "blocked": 2,
        "refunds_approved": 1,
        "refunds_rejected": 1,
        "errors": 1,
    }
    assert set(result) == SUMMARY_KEYS
    assert result == expected


def test_L7b_blocked_counts_guardrail_and_prompt_leak(tmp_path: Path) -> None:
    path = tmp_path / "logs" / "copilot.jsonl"
    _log_event(
        path,
        "guardrail_blocked",
        level="WARNING",
        rule="empty",
        text="",
    )
    _log_event(
        path,
        "guardrail_blocked",
        level="WARNING",
        rule="too_long",
        text="111",
    )
    _log_event(path, "prompt_leak_blocked", level="WARNING")

    result = _summarize_logs(path)
    assert result["blocked"] == 3


def test_L7c_refund_approvals_count_approve_auto_and_reject(tmp_path: Path) -> None:
    path = tmp_path / "logs" / "copilot.jsonl"
    for decision in ("approve", "auto", "reject"):
        _log_event(
            path,
            "approval",
            tool="issue_refund",
            decision=decision,
            reason="damaged",
        )
    _log_event(
        path,
        "approval",
        tool="get_order",
        decision="approve",
        reason="not a refund",
    )

    result = _summarize_logs(path)
    assert result["refunds_approved"] == 2
    assert result["refunds_rejected"] == 1


def test_L7d_errors_counts_only_error_level(tmp_path: Path) -> None:
    path = tmp_path / "logs" / "copilot.jsonl"
    _log_event(path, "error", level="ERROR", where="test", error="boom")
    _log_event(
        path,
        "guardrail_blocked",
        level="WARNING",
        rule="jailbreak",
        text="blocked",
    )
    _log_event(path, "message_out", text="ok")

    result = _summarize_logs(path)
    assert result["errors"] == 1


def test_L7e_missing_log_file_summary_all_zeros(tmp_path: Path) -> None:
    path = tmp_path / "logs" / "does-not-exist.jsonl"
    result = _summarize_logs(path)

    assert set(result) == SUMMARY_KEYS
    assert result == {key: 0 for key in SUMMARY_KEYS}


# L8: logs and logs --last CLI commands


def test_L8a_logs_command_prints_summary_counts(tmp_path: Path) -> None:
    log_path = tmp_path / "logs" / "copilot.jsonl"
    events = [
        {
            "time": "2026-12-21T14:05:09",
            "level": "INFO",
            "event": "message_in",
            "thread_id": "t-1",
            "text": "one",
            "chars": 3,
        },
        {
            "time": "2026-12-21T14:05:10",
            "level": "INFO",
            "event": "message_in",
            "thread_id": "t-1",
            "text": "two",
            "chars": 3,
        },
        {
            "time": "2026-12-21T14:05:11",
            "level": "INFO",
            "event": "message_out",
            "thread_id": "t-1",
            "text": "reply",
        },
        {
            "time": "2026-12-21T14:05:12",
            "level": "INFO",
            "event": "tool_call",
            "thread_id": "t-1",
            "tool": "get_order",
            "args": {"order_id": "QB-1001"},
            "ok": True,
            "ms": 5,
        },
        {
            "time": "2026-12-21T14:05:13",
            "level": "INFO",
            "event": "tool_call",
            "thread_id": "t-1",
            "tool": "get_order",
            "args": {"order_id": "QB-9999"},
            "ok": False,
            "ms": 7,
        },
        {
            "time": "2026-12-21T14:05:14",
            "level": "ERROR",
            "event": "error",
            "thread_id": "t-1",
            "where": "tool:get_order",
            "error": "boom",
        },
    ]
    _write_jsonl(log_path, events)

    result = _run_cli(tmp_path, "logs")
    assert result.returncode == 0, result.stderr
    assert "Traceback" not in result.stderr
    expected = {
        "messages_in": 2,
        "messages_out": 1,
        "tool_calls": 2,
        "tool_errors": 1,
        "blocked": 0,
        "refunds_approved": 0,
        "refunds_rejected": 0,
        "errors": 1,
    }
    for key, value in expected.items():
        labels = (key, key.replace("_", " "))
        assert any(
            re.search(rf"{re.escape(label)}\D*{value}\b", result.stdout, re.IGNORECASE)
            for label in labels
        ), result.stdout


def test_L8b_logs_last_20_prints_exact_last_20_readable_lines(tmp_path: Path) -> None:
    log_path = tmp_path / "logs" / "copilot.jsonl"
    events = [
        {
            "time": f"2026-12-21T14:05:{index:02d}",
            "level": "INFO",
            "event": "message_out",
            "thread_id": "t-1",
            "text": f"marker-{index:02d}",
        }
        for index in range(1, 31)
    ]
    _write_jsonl(log_path, events)

    result = _run_cli(tmp_path, "logs", "--last", "20")
    assert result.returncode == 0, result.stderr
    assert "Traceback" not in result.stderr
    out_lines = [line for line in result.stdout.splitlines() if line.strip()]
    assert len(out_lines) == 20
    for line in out_lines:
        assert not line.lstrip().startswith("{")
    output = "\n".join(out_lines)
    for index in range(11, 31):
        assert f"marker-{index:02d}" in output
    for index in range(1, 11):
        assert f"marker-{index:02d}" not in output


def test_L8c_logs_last_20_prints_all_when_fewer_lines(tmp_path: Path) -> None:
    log_path = tmp_path / "logs" / "copilot.jsonl"
    events = [
        {
            "time": f"2026-12-21T14:05:{index:02d}",
            "level": "INFO",
            "event": "message_out",
            "thread_id": "t-1",
            "text": f"short-{index:02d}",
        }
        for index in range(1, 6)
    ]
    _write_jsonl(log_path, events)

    result = _run_cli(tmp_path, "logs", "--last", "20")
    assert result.returncode == 0, result.stderr
    assert "Traceback" not in result.stderr
    out_lines = [line for line in result.stdout.splitlines() if line.strip()]
    assert len(out_lines) == 5
    output = "\n".join(out_lines)
    for index in range(1, 6):
        assert f"short-{index:02d}" in output


def test_L8d_logs_command_handles_missing_file_without_crash(tmp_path: Path) -> None:
    for args in (("logs",), ("logs", "--last", "20")):
        result = _run_cli(tmp_path, *args)
        assert result.returncode == 0, (args, result.stderr)
        assert "Traceback" not in result.stderr
        combined = (result.stdout + "\n" + result.stderr).lower()
        assert "log" in combined
        assert any(
            phrase in combined
            for phrase in ("no ", "not found", "missing", "does not exist")
        ), combined


# Edge cases


def test_edge_reserved_log_fields_are_not_overwritten(tmp_path: Path) -> None:
    path = tmp_path / "logs" / "copilot.jsonl"
    returned = _log_event(
        path,
        "message_in",
        level="INFO",
        time="1999-01-01T00:00:00",
        thread_id="thread-real",
        text="hello",
        chars=5,
    )

    line = _read_lines(path)[0]
    assert line == returned
    assert line["time"] != "1999-01-01T00:00:00"
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}", line["time"])
    assert line["event"] == "message_in"
    assert line["level"] == "INFO"
    assert line["thread_id"] == "thread-real"


def test_edge_exact_500_char_message_is_kept(tmp_path: Path) -> None:
    path = tmp_path / "logs" / "copilot.jsonl"
    text = "a" * 500
    _log_event(path, "message_in", text=text, chars=500)

    event = _read_lines(path)[0]
    assert event["text"] == text
    assert len(event["text"]) == 500
    assert event["chars"] == 500


def test_edge_zero_ms_tool_call_logs_zero(tmp_path: Path) -> None:
    path = tmp_path / "logs" / "copilot.jsonl"
    _log_event(
        path,
        "tool_call",
        tool="get_order",
        args={"order_id": "QB-1001"},
        ok=True,
        ms=0,
    )

    event = _read_lines(path)[0]
    assert event["ms"] == 0
    assert isinstance(event["ms"], int)
    assert event["ok"] is True


def test_edge_blank_and_malformed_log_lines_are_skipped(tmp_path: Path) -> None:
    path = tmp_path / "logs" / "copilot.jsonl"
    path.parent.mkdir(parents=True)
    valid_one = json.dumps(
        {
            "time": "2026-12-21T14:05:09",
            "level": "INFO",
            "event": "message_in",
            "thread_id": "t-1",
            "text": "hello",
            "chars": 5,
        }
    )
    valid_two = json.dumps(
        {
            "time": "2026-12-21T14:05:10",
            "level": "INFO",
            "event": "tool_call",
            "thread_id": "t-1",
            "tool": "get_order",
            "args": {"order_id": "QB-1001"},
            "ok": True,
            "ms": 1,
        }
    )
    path.write_text(
        "\n".join([valid_one, "", "   ", "{not valid json", valid_two]) + "\n",
        encoding="utf-8",
    )

    result = _summarize_logs(path)
    assert set(result) == SUMMARY_KEYS
    assert result["messages_in"] == 1
    assert result["tool_calls"] == 1
    assert result["tool_errors"] == 0
    assert result["errors"] == 0
