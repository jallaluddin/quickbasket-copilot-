"""Terminal commands for QuickBasket Support Copilot."""

import argparse
import json
from pathlib import Path
from typing import Any, Sequence

from copilot.logs import summarize_logs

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


def build_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser."""

    parser = argparse.ArgumentParser(prog="copilot.cli")
    subparsers = parser.add_subparsers(dest="command")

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
    if args.command == "logs":
        return _run_logs_command(DEFAULT_LOG_PATH, args.last)
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
