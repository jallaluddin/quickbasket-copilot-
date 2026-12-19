"""Terminal commands for QuickBasket Support Copilot."""

import argparse
import json
import uuid
from pathlib import Path
from typing import Any, Sequence

from copilot.agent import build_agent
from copilot.config import get_model
from copilot.logs import _sanitize_value, _secret_values, summarize_logs
from copilot.store import Store

DEFAULT_LOG_PATH = Path("logs/copilot.jsonl")


def _format_value(value: Any) -> str:
    if isinstance(value, str):
        return value.replace("\n", " ")
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def _format_event(event: dict[str, Any]) -> str:
    parts: list[str] = []
    for key in ("time", "level", "event", "thread_id"):
        if key in event:
            parts.append(_format_value(event[key]))
    for key, value in event.items():
        if key in {"time", "level", "event", "thread_id"}:
            continue
        parts.append(f"{key}={_format_value(value)}")
    return " | ".join(parts)


def _read_last_lines(log_path: Path, last: int) -> list[str]:
    if not log_path.is_file():
        return []
    lines = [
        line.strip()
        for line in log_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    selected = lines[-last:] if last > 0 else []
    formatted: list[str] = []
    for line in selected:
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            formatted.append(line)
            continue
        if isinstance(event, dict):
            formatted.append(_format_event(event))
        else:
            formatted.append(line)
    return formatted


def _run_logs_command(log_path: Path, last: int | None) -> int:
    if not log_path.is_file():
        print(f"No log file found at {log_path}. Nothing to show.")
        return 0
    if last is None:
        summary = summarize_logs(log_path)
        for key, value in summary.items():
            print(f"{key}: {value}")
        return 0
    for line in _read_last_lines(log_path, last):
        print(line)
    return 0


def _message_text(message: Any) -> str:
    content = getattr(message, "content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for part in content:
            if isinstance(part, str):
                parts.append(part)
            elif isinstance(part, dict):
                parts.append(str(part.get("text", part)))
            else:
                parts.append(str(part))
        return "\n".join(parts)
    return str(content)


def _safe_display(value: Any) -> str:
    """Mask personal data and configured secrets before terminal display."""

    sanitized = _sanitize_value(value, _secret_values())
    if isinstance(sanitized, str):
        return sanitized
    return json.dumps(sanitized, ensure_ascii=False)


def _run_turn(agent: Any, message: str, thread_id: str) -> str | None:
    """Stream one chat turn, showing tool steps and returning the final reply."""

    config = {"configurable": {"thread_id": thread_id}}
    final_reply: str | None = None
    for chunk in agent.stream(
        {"messages": [{"role": "user", "content": message}]},
        config=config,
        stream_mode="updates",
    ):
        if not isinstance(chunk, dict):
            continue
        for update in chunk.values():
            if not isinstance(update, dict):
                continue
            for item in update.get("messages", []):
                tool_calls = getattr(item, "tool_calls", None)
                if tool_calls:
                    for call in tool_calls:
                        name = call.get("name", "")
                        args = _safe_display(call.get("args", {}))
                        print(f"Using tool: {name}({args})")
                elif getattr(item, "type", None) == "ai":
                    text = _message_text(item)
                    if text.strip():
                        final_reply = text
    return final_reply


def _run_chat_command() -> int:
    model = get_model()
    store = Store()
    agent = build_agent(model, store)
    thread_id = uuid.uuid4().hex

    while True:
        try:
            raw = input("You: ")
        except (EOFError, KeyboardInterrupt):
            break

        text = raw.strip()
        if not text:
            continue

        command = text.lower()
        if command == "exit":
            break
        if command == "new":
            thread_id = uuid.uuid4().hex
            print("Started a new chat.")
            continue

        reply = _run_turn(agent, text, thread_id)
        if reply is not None:
            print(reply)
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser."""

    parser = argparse.ArgumentParser(prog="copilot.cli")
    subparsers = parser.add_subparsers(dest="command")

    subparsers.add_parser("chat", help="Chat with the QuickBasket copilot.")

    logs_parser = subparsers.add_parser("logs", help="Show log summary or recent lines.")
    logs_parser.add_argument(
        "--last",
        type=int,
        default=None,
        metavar="N",
        help="Print only the last N log lines in a readable form.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the requested CLI command."""

    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "chat":
        return _run_chat_command()
    if args.command == "logs":
        return _run_logs_command(DEFAULT_LOG_PATH, args.last)
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
