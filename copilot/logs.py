"""JSON Lines logging and log summary helpers (L1-L4, L6, L7)."""

import json
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from copilot.safety import mask_pii

_RESERVED_KEYS = {"time", "level", "event", "thread_id"}
_TEXT_LIMITS = {
    "message_in": 500,
    "message_out": 500,
    "guardrail_blocked": 200,
}
_SECRET_MARKERS = ("KEY", "TOKEN", "SECRET", "PASSWORD", "CREDENTIAL", "AUTH")
_EVENT_LEVELS = {
    "guardrail_blocked": "WARNING",
    "prompt_leak_blocked": "WARNING",
    "chat_flagged": "WARNING",
    "error": "ERROR",
}
_WORD_DIGIT_BOUNDARY = re.compile(r"(?<=[A-Za-z_])(?=\d)|(?<=\d)(?=[A-Za-z_])")
_PLACEHOLDER = "\x00"
_SUMMARY_KEYS = (
    "messages_in",
    "messages_out",
    "tool_calls",
    "tool_errors",
    "blocked",
    "refunds_approved",
    "refunds_rejected",
    "errors",
)


def _secret_values() -> list[str]:
    """Return configured secret values from the environment, longest first."""

    values: set[str] = set()
    for name, value in os.environ.items():
        upper_name = name.upper()
        if any(marker in upper_name for marker in _SECRET_MARKERS):
            if value and len(value) >= 4:
                values.add(value)
    return sorted(values, key=len, reverse=True)


def _redact_secrets(text: str, secrets: list[str]) -> str:
    redacted = text
    for secret in secrets:
        redacted = redacted.replace(secret, "[REDACTED]")
    return redacted


def redact_secrets(text: str) -> str:
    """Replace configured secret values in text with [REDACTED]."""

    if not isinstance(text, str):
        text = str(text)
    return _redact_secrets(text, _secret_values())


def _mask_text_bounded(text: str) -> str:
    """Mask PII with mask_pii, including digits directly after a letter."""

    first_pass = mask_pii(text)
    guarded = _WORD_DIGIT_BOUNDARY.sub(_PLACEHOLDER, first_pass)
    return mask_pii(guarded).replace(_PLACEHOLDER, "")


def _sanitize_text(text: str, secrets: list[str]) -> str:
    redacted = _redact_secrets(text, secrets)
    return _mask_text_bounded(redacted)


def _sanitize_value(value: Any, secrets: list[str]) -> Any:
    if isinstance(value, str):
        return _sanitize_text(value, secrets)
    if isinstance(value, dict):
        return {
            _sanitize_value(key, secrets) if isinstance(key, str) else key: _sanitize_value(
                item, secrets
            )
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_sanitize_value(item, secrets) for item in value]
    if isinstance(value, tuple):
        return [_sanitize_value(item, secrets) for item in value]
    return value


def _truncate_event_text(event: str, fields: dict[str, Any]) -> None:
    limit = _TEXT_LIMITS.get(event)
    text = fields.get("text")
    if limit is not None and isinstance(text, str) and len(text) > limit:
        fields["text"] = text[:limit]


def log_event(
    path: str | Path, event: str, level: str = "INFO", **fields: Any
) -> dict[str, Any]:
    """Append one masked JSON line to the log file and return the written dict."""

    secrets = _secret_values()
    if level == "INFO":
        level = _EVENT_LEVELS.get(event, level)
    record: dict[str, Any] = {
        "time": datetime.now().isoformat(timespec="seconds"),
        "level": level,
        "event": event,
    }

    thread_id = fields.get("thread_id")
    if thread_id is not None:
        record["thread_id"] = _sanitize_value(thread_id, secrets)

    details: dict[str, Any] = {}
    for key, value in fields.items():
        if key in _RESERVED_KEYS:
            continue
        details[key] = _sanitize_value(value, secrets)
    _truncate_event_text(event, details)
    record.update(details)

    log_path = Path(path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record


def _empty_summary() -> dict[str, int]:
    return {key: 0 for key in _SUMMARY_KEYS}


def _read_events(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    events: list[dict[str, Any]] = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    for line in lines:
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict):
            events.append(event)
    return events


def summarize_logs(path: str | Path) -> dict[str, int]:
    """Count key log events in a log file; a missing file gives all zeros."""

    summary = _empty_summary()
    for event in _read_events(Path(path)):
        name = event.get("event")
        if name == "message_in":
            summary["messages_in"] += 1
        elif name == "message_out":
            summary["messages_out"] += 1
        elif name == "tool_call":
            summary["tool_calls"] += 1
            if event.get("ok") is False:
                summary["tool_errors"] += 1
        elif name in {"guardrail_blocked", "prompt_leak_blocked"}:
            summary["blocked"] += 1
        elif name == "approval" and event.get("tool") == "issue_refund":
            decision = event.get("decision")
            if decision in {"approve", "auto"}:
                summary["refunds_approved"] += 1
            elif decision == "reject":
                summary["refunds_rejected"] += 1
        if event.get("level") == "ERROR":
            summary["errors"] += 1
    return summary
