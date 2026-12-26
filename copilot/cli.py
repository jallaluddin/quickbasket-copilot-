"""Terminal commands for QuickBasket Support Copilot."""

import argparse
import json
import os
import uuid
from collections.abc import Iterable
from pathlib import Path
from typing import Any, Sequence

from langgraph.types import Command

from copilot.agent import build_agent
from copilot.config import get_embeddings, get_model, get_vector_client
from copilot.knowledge import build_index
from copilot.logs import (
    _sanitize_text,
    _sanitize_value,
    _secret_values,
    log_event,
    summarize_logs,
)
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


def _consume_updates(chunks: Iterable[Any]) -> tuple[str | None, tuple[Any, ...]]:
    """Read update chunks, returning the last reply and any approval interrupts."""

    final_reply: str | None = None
    interrupts: tuple[Any, ...] = ()
    for chunk in chunks:
        if not isinstance(chunk, dict):
            continue
        pending = chunk.get("__interrupt__")
        if pending:
            interrupts = tuple(pending)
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
    return final_reply, interrupts


def _read_decision() -> str | None:
    """Ask for an approve or reject decision; None ends the turn."""

    while True:
        try:
            answer = input("Decision (a = approve, r = reject): ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            return None
        if answer in {"a", "approve", "y", "yes"}:
            return "approve"
        if answer in {"r", "reject", "n", "no"}:
            return "reject"
        print("Please enter a = approve or r = reject.")


def _read_reason() -> str | None:
    """Ask for the required decision reason; None ends the turn."""

    while True:
        try:
            reason = input("Reason: ").strip()
        except (EOFError, KeyboardInterrupt):
            return None
        if reason:
            return reason
        print("A reason is required.")


def _approval_prompt(
    interrupts: Sequence[Any], thread_id: str
) -> list[dict[str, str]] | None:
    """Show each pending action and collect staff decisions with reasons."""

    requests: list[dict[str, Any]] = []
    for interrupt in interrupts:
        value = getattr(interrupt, "value", None)
        if isinstance(value, dict):
            requests.extend(value.get("action_requests") or [])
    if not requests:
        return []

    for request in requests:
        description = request.get("description")
        if description:
            print(description)
        else:
            name = request.get("name", "")
            args = _safe_display(request.get("args", {}))
            print(f"Approval needed for {name}({args})")

    decisions: list[dict[str, str]] = []
    for request in requests:
        decision = _read_decision()
        if decision is None:
            return None
        reason = _read_reason()
        if reason is None:
            return None
        log_event(
            DEFAULT_LOG_PATH,
            "approval",
            thread_id=thread_id,
            tool=str(request.get("name", "issue_refund")),
            decision=decision,
            reason=reason,
        )
        if decision == "reject":
            decisions.append({"type": "reject", "message": reason})
        else:
            decisions.append({"type": "approve"})
    return decisions


def _run_turn(agent: Any, message: str, thread_id: str) -> str | None:
    """Stream one chat turn, handling approval pauses, and return the final reply."""

    config = {"configurable": {"thread_id": thread_id}}
    stream_input: Any = {"messages": [{"role": "user", "content": message}]}
    final_reply: str | None = None

    while True:
        reply, interrupts = _consume_updates(
            agent.stream(stream_input, config=config, stream_mode="updates")
        )
        if reply is not None:
            final_reply = reply
        if not interrupts:
            return final_reply

        decisions = _approval_prompt(interrupts, thread_id)
        if decisions is None:
            return final_reply
        stream_input = Command(resume={"decisions": decisions})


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


def _run_staff_status_command(ticket_id: str, status: str) -> int:
    """Change a ticket status through the staff desk and log the update."""

    try:
        from copilot.tickets import TicketDesk
    except ModuleNotFoundError as error:
        if error.name == "copilot.tickets":
            print("The Feature 06 ticket desk is not available.")
            return 1
        raise

    db_path = os.getenv("DB_PATH", "db/quickbasket.db")
    desk = TicketDesk(db_path=db_path)

    ticket = desk.get(ticket_id)
    if ticket is None:
        print(f"Ticket {ticket_id} not found.")
        return 1

    customer_id = str(ticket.get("customer_id", ""))

    result = desk.set_status(ticket_id, status)
    if not result.get("ok"):
        print(result.get("error", "Status transition not allowed."))
        return 1

    log_event(
        DEFAULT_LOG_PATH,
        "ticket_updated",
        level="INFO",
        customer_id=customer_id,
        ticket_id=ticket_id,
        status=status,
    )
    return 0


def _run_staff_ticket_command(ticket_id: str) -> int:
    """Show all details of a ticket to staff."""

    try:
        from copilot.tickets import TicketDesk
    except ModuleNotFoundError as error:
        if error.name == "copilot.tickets":
            print("The Feature 06 ticket desk is not available.")
            return 1
        raise

    db_path = os.getenv("DB_PATH", "db/quickbasket.db")
    desk = TicketDesk(db_path=db_path)

    ticket = desk.get(ticket_id)
    if ticket is None:
        print(f"Ticket {ticket_id} not found.")
        return 1

    for key, value in ticket.items():
        if value is not None and value != "":
            print(f"{key}: {value}")
    return 0


def _run_staff_tickets_command() -> int:
    """List open tickets, urgent first then oldest."""

    try:
        from copilot.tickets import TicketDesk
    except ModuleNotFoundError as error:
        if error.name == "copilot.tickets":
            print("The Feature 06 ticket desk is not available.")
            return 1
        raise

    db_path = os.getenv("DB_PATH", "db/quickbasket.db")
    desk = TicketDesk(db_path=db_path)

    tickets = desk.open_tickets()
    for ticket in tickets:
        print(
            f"{ticket['ticket_id']} | {ticket['customer_id']} | "
            f"{ticket['priority']} | {ticket['status']} | {ticket['summary']}"
        )
    return 0


def _run_staff_reply_command(ticket_id: str, text: str) -> int:
    """Save a masked staff reply to a ticket."""

    try:
        from copilot.tickets import TicketDesk
    except ModuleNotFoundError as error:
        if error.name == "copilot.tickets":
            print("The Feature 06 ticket desk is not available.")
            return 1
        raise

    db_path = os.getenv("DB_PATH", "db/quickbasket.db")
    desk = TicketDesk(db_path=db_path)

    ticket = desk.get(ticket_id)
    if ticket is None:
        print(f"Ticket {ticket_id} not found.")
        return 1

    customer_id = str(ticket.get("customer_id", ""))

    result = desk.reply(ticket_id, text)
    if not result.get("ok"):
        print(result.get("error", "Reply could not be saved."))
        return 1

    log_event(
        DEFAULT_LOG_PATH,
        "ticket_updated",
        level="INFO",
        customer_id=customer_id,
        ticket_id=ticket_id,
        status="waiting_on_customer",
    )
    return 0


def _run_staff_approve_command(ticket_id: str) -> int:
    """Approve a refund ticket after rechecking all refund rules."""

    try:
        from copilot.tickets import TicketDesk, approve_refund_ticket
    except ModuleNotFoundError as error:
        if error.name == "copilot.tickets":
            print("The Feature 06 ticket desk is not available.")
            return 1
        raise

    db_path = os.getenv("DB_PATH", "db/quickbasket.db")
    desk = TicketDesk(db_path=db_path)

    ticket = desk.get(ticket_id)
    if ticket is None:
        print(f"Ticket {ticket_id} not found.")
        return 1

    customer_id = str(ticket.get("customer_id", ""))
    store = Store(data_dir="data", db_path=db_path)

    result = approve_refund_ticket(desk, store, ticket_id)
    if not result.get("ok"):
        print(result.get("error", "Refund could not be approved."))
        return 1

    log_event(
        DEFAULT_LOG_PATH,
        "refund_paid",
        level="INFO",
        customer_id=customer_id,
        ticket_id=ticket_id,
        refund_id=result["refund_id"],
        amount=result["amount"],
    )
    print(
        f"Refund approved: {result['refund_id']} for Rs {result['amount']}."
    )
    return 0


def _run_staff_reject_command(ticket_id: str, reason: str) -> int:
    """Reject a refund ticket with a required reason."""

    try:
        from copilot.tickets import TicketDesk, reject_refund_ticket
    except ModuleNotFoundError as error:
        if error.name == "copilot.tickets":
            print("The Feature 06 ticket desk is not available.")
            return 1
        raise

    db_path = os.getenv("DB_PATH", "db/quickbasket.db")
    desk = TicketDesk(db_path=db_path)

    ticket = desk.get(ticket_id)
    if ticket is None:
        print(f"Ticket {ticket_id} not found.")
        return 1

    customer_id = str(ticket.get("customer_id", ""))

    try:
        reject_refund_ticket(desk, ticket_id, reason)
    except ValueError as error:
        print(str(error))
        return 1

    log_event(
        DEFAULT_LOG_PATH,
        "ticket_updated",
        level="INFO",
        customer_id=customer_id,
        ticket_id=ticket_id,
        status="resolved",
    )
    return 0


def _run_rebuild_index_command() -> int:
    """Rebuild the help index and print the page and chunk counts."""

    try:
        index_name = os.getenv("PINECONE_INDEX_NAME")
        if not index_name:
            raise ValueError("PINECONE_INDEX_NAME is missing from your .env file.")
        result = build_index(
            get_vector_client(), get_embeddings(), index_name=index_name
        )
    except Exception as exc:
        reason = _sanitize_text(str(exc), _secret_values())
        print(f"Rebuild failed: {reason[:300]}")
        return 1

    print(f"Pages: {result['pages']}")
    print(f"Chunks: {result['chunks']}")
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

    subparsers.add_parser(
        "rebuild-index",
        help="Rebuild the help-center index from the Markdown help pages.",
    )

    staff_parser = subparsers.add_parser("staff", help="Staff desk commands.")
    staff_subparsers = staff_parser.add_subparsers(dest="staff_command")

    status_parser = staff_subparsers.add_parser(
        "status", help="Change a ticket status."
    )
    status_parser.add_argument("ticket_id")
    status_parser.add_argument("status")

    ticket_parser = staff_subparsers.add_parser(
        "ticket", help="Show all details of a ticket."
    )
    ticket_parser.add_argument("ticket_id")

    reply_parser = staff_subparsers.add_parser(
        "reply", help="Reply to a ticket."
    )
    reply_parser.add_argument("ticket_id")
    reply_parser.add_argument("text")

    approve_parser = staff_subparsers.add_parser(
        "approve", help="Approve a refund ticket."
    )
    approve_parser.add_argument("ticket_id")

    reject_parser = staff_subparsers.add_parser(
        "reject", help="Reject a refund ticket."
    )
    reject_parser.add_argument("ticket_id")
    reject_parser.add_argument("reason")

    tickets_parser = staff_subparsers.add_parser(
        "tickets", help="List open tickets."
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
    if args.command == "rebuild-index":
        return _run_rebuild_index_command()
    if args.command == "staff":
        if args.staff_command == "status":
            return _run_staff_status_command(args.ticket_id, args.status)
        if args.staff_command == "ticket":
            return _run_staff_ticket_command(args.ticket_id)
        if args.staff_command == "tickets":
            return _run_staff_tickets_command()
        if args.staff_command == "reply":
            return _run_staff_reply_command(args.ticket_id, args.text)
        if args.staff_command == "approve":
            return _run_staff_approve_command(args.ticket_id)
        if args.staff_command == "reject":
            return _run_staff_reject_command(args.ticket_id, args.reason)
        return 0
    parser.print_help()


if __name__ == "__main__":
    raise SystemExit(main())
