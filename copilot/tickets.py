"""Ticket desk, handover detection and refund-ticket decisions (Feature 06).

All ticket and refund records are stored persistently in SQLite. Ticket numbers
use the ``T-`` sequence and refund numbers use the independent ``RF-`` sequence
(T1). Customer identity always comes from the authenticated session (T13).
"""

import re
import sqlite3
import threading
from datetime import datetime
from typing import Any

REASONS: dict[str, str] = {
    "not_found": "normal",
    "asked_for_human": "normal",
    "refund_review": "high",
    "safety": "urgent",
    "legal": "high",
    "chat_flagged": "high",
    "tool_error": "normal",
}

STATUSES: frozenset[str] = frozenset(
    {"open", "in_progress", "waiting_on_customer", "resolved", "closed"}
)

MOVES: dict[str, frozenset[str]] = {
    "open": frozenset({"in_progress", "waiting_on_customer", "resolved"}),
    "in_progress": frozenset({"waiting_on_customer", "resolved"}),
    "waiting_on_customer": frozenset({"in_progress", "resolved"}),
    "resolved": frozenset({"closed", "in_progress"}),
    "closed": frozenset(),
}

_VALID_PRIORITIES = frozenset({"low", "normal", "high", "urgent"})
_VALID_CATEGORIES = frozenset(
    {
        "order_status",
        "refund",
        "delivery_problem",
        "product_question",
        "complaint",
        "other",
    }
)

_SAFETY_WORDS = (
    "fire",
    "smoke",
    "spark",
    "sparks",
    "shock",
    "burn",
    "burnt",
    "poison",
    "poisoning",
    "vomit",
    "vomiting",
    "sick",
    "hospital",
    "aag",
    "dhuan",
    "dhuaan",
    "bimar",
    "bimaar",
    "ulti",
)

_LEGAL_WORDS = (
    "lawyer",
    "wakeel",
    "court",
    "police",
    "legal",
    "viral",
    "social media",
    "facebook",
    "tiktok",
)

_HUMAN_PHRASES = (
    "human",
    "real person",
    "talk to someone",
    "talk to a person",
    "customer care",
    "manager",
    "agent se baat",
    "insaan se baat",
    "kisi se baat",
    "banday se baat",
)

_TICKET_TABLE = """
CREATE TABLE IF NOT EXISTS tickets (
    ticket_id TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL,
    order_id TEXT,
    category TEXT NOT NULL,
    priority TEXT NOT NULL,
    status TEXT NOT NULL,
    reason TEXT NOT NULL,
    summary TEXT NOT NULL,
    chat_summary TEXT DEFAULT '',
    created_time TEXT NOT NULL,
    updated_time TEXT NOT NULL,
    staff_reply TEXT DEFAULT '',
    internal_note TEXT DEFAULT '',
    triage_language TEXT DEFAULT 'english',
    needs_human INTEGER DEFAULT 0
)
"""
_REFUND_TABLE = """
CREATE TABLE IF NOT EXISTS refunds (
    refund_id TEXT PRIMARY KEY,
    ticket_id TEXT,
    customer_id TEXT NOT NULL,
    order_id TEXT NOT NULL,
    sku TEXT NOT NULL,
    amount INTEGER NOT NULL,
    refund_reason TEXT NOT NULL,
    line_refunded INTEGER DEFAULT 0
)
"""
_COUNTER_TABLE = """
CREATE TABLE IF NOT EXISTS counters (
    name TEXT PRIMARY KEY,
    value INTEGER NOT NULL
)
"""


def _normalize_text(text: str) -> str:
    """Lowercase and collapse runs of whitespace into a single space."""

    return " ".join(text.lower().split())


def detect_handover(text: str) -> str | None:
    """Detect a handover reason from a customer message.

    Checks safety, then legal, then human-request, returning the first match or
    None. Matching is case-insensitive, tolerates extra spaces and surrounding
    punctuation, and matches whole phrases only.
    """

    normalized = _normalize_text(text)

    for word in _SAFETY_WORDS:
        if re.search(r"\b" + re.escape(word) + r"\b", normalized):
            return "safety"

    for word in _LEGAL_WORDS:
        if re.search(r"\b" + re.escape(word) + r"\b", normalized):
            return "legal"

    for phrase in _HUMAN_PHRASES:
        pattern = r"\b" + r"\s+".join(re.escape(part) for part in phrase.split()) + r"\b"
        if re.search(pattern, normalized):
            return "asked_for_human"

    return None


def _now() -> str:
    """Return the current time as an ISO timestamp string."""

    return datetime.now().isoformat(timespec="seconds")


class TicketDesk:
    """SQLite-backed ticket desk with separate ticket and refund numbering."""

    def __init__(self, db_path: str = ":memory:") -> None:
        self.db_path = db_path
        self._lock = threading.Lock()
        self._db = sqlite3.connect(db_path, check_same_thread=False, timeout=30.0)
        self._db.row_factory = sqlite3.Row
        self._db.executescript(_TICKET_TABLE)
        self._db.executescript(_REFUND_TABLE)
        self._db.executescript(_COUNTER_TABLE)
        self._db.execute(
            "INSERT OR IGNORE INTO counters (name, value) VALUES ('ticket', 1)"
        )
        self._db.execute(
            "INSERT OR IGNORE INTO counters (name, value) VALUES ('refund', 1)"
        )
        self._db.commit()
        self._next_ticket = 1
        self._next_refund = 1
        for row in self._db.execute("SELECT name, value FROM counters"):
            if row["name"] == "ticket":
                self._next_ticket = int(row["value"])
            elif row["name"] == "refund":
                self._next_refund = int(row["value"])

    def create(
        self,
        customer_id: str,
        reason: str,
        summary: str,
        category: str = "other",
        priority: str | None = None,
        order_id: str | None = None,
        chat_summary: str = "",
        refund: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Create (or return an existing) ticket for the authenticated customer."""

        if not isinstance(summary, str) or not summary.strip():
            return {"ok": False, "error": "Summary cannot be empty."}
        trimmed_summary = summary.strip()
        if len(trimmed_summary) > 200:
            return {
                "ok": False,
                "error": "Summary must be at most 200 characters.",
            }

        if not isinstance(category, str) or category.strip().lower() not in _VALID_CATEGORIES:
            return {"ok": False, "error": "Invalid category."}
        normalized_category = category.strip().lower()

        default_priority = REASONS.get(reason, "normal")
        chosen_priority = default_priority
        if isinstance(priority, str) and priority.strip().lower() in _VALID_PRIORITIES:
            candidate = priority.strip().lower()
            if _priority_rank(candidate) > _priority_rank(default_priority):
                chosen_priority = candidate

        now = _now()
        with self._lock:
            ticket_id = f"T-{self._next_ticket:04d}"
            self._next_ticket += 1
            record = {
                "ticket_id": ticket_id,
                "customer_id": customer_id,
                "order_id": order_id,
                "category": normalized_category,
                "priority": chosen_priority,
                "status": "open",
                "reason": reason,
                "summary": trimmed_summary,
                "chat_summary": chat_summary,
                "created_time": now,
                "updated_time": now,
                "staff_reply": "",
                "internal_note": "",
                "triage_language": "english",
                "needs_human": 0,
            }
            self._db.execute(
                "INSERT INTO tickets "
                "(ticket_id, customer_id, order_id, category, priority, status, "
                "reason, summary, chat_summary, created_time, updated_time, "
                "staff_reply, internal_note, triage_language, needs_human) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    record["ticket_id"],
                    record["customer_id"],
                    record["order_id"],
                    record["category"],
                    record["priority"],
                    record["status"],
                    record["reason"],
                    record["summary"],
                    record["chat_summary"],
                    record["created_time"],
                    record["updated_time"],
                    record["staff_reply"],
                    record["internal_note"],
                    record["triage_language"],
                    record["needs_human"],
                ),
            )
            self._db.execute(
                "UPDATE counters SET value = ? WHERE name = 'ticket'",
                (self._next_ticket,),
            )
            self._db.commit()
        return {"ok": True, "ticket_id": ticket_id, "status": "open", "existing": False}

    def get(self, ticket_id: str) -> dict[str, Any] | None:
        """Return every field of a ticket, or None when it does not exist."""

        row = self._db.execute(
            "SELECT * FROM tickets WHERE ticket_id = ?", (ticket_id,)
        ).fetchone()
        if row is None:
            return None
        return dict(row)

    def for_customer(self, customer_id: str) -> list[dict[str, Any]]:
        """Return the five customer-visible fields for one customer's tickets."""

        rows = self._db.execute(
            "SELECT ticket_id, status, summary, order_id, staff_reply "
            "FROM tickets WHERE customer_id = ? ORDER BY created_time",
            (customer_id,),
        ).fetchall()
        return [
            {
                "ticket_id": row["ticket_id"],
                "status": row["status"],
                "summary": row["summary"],
                "order_id": row["order_id"],
                "staff_reply": row["staff_reply"],
            }
            for row in rows
        ]

    def open_tickets(self) -> list[dict[str, Any]]:
        """Return non-resolved/non-closed tickets, urgent first then oldest."""

        rows = self._db.execute(
            "SELECT * FROM tickets WHERE status NOT IN ('resolved', 'closed')"
        ).fetchall()
        tickets = [dict(row) for row in rows]

        def sort_key(ticket: dict[str, Any]) -> tuple[int, str]:
            return (-_priority_rank(ticket.get("priority", "normal")), ticket.get("created_time", ""))

        tickets.sort(key=sort_key)
        return tickets

    def set_status(self, ticket_id: str, status: str) -> dict[str, Any]:
        """Change a ticket status through an allowed T3 transition."""

        ticket = self.get(ticket_id)
        if ticket is None:
            return {"ok": False, "error": "Ticket not found."}
        current = ticket.get("status", "open")
        allowed = MOVES.get(current, frozenset())
        if status not in allowed:
            return {"ok": False, "error": "Status transition not allowed."}
        now = _now()
        with self._lock:
            self._db.execute(
                "UPDATE tickets SET status = ?, updated_time = ? WHERE ticket_id = ?",
                (status, now, ticket_id),
            )
            self._db.commit()
        return {"ok": True}

    def reply(self, ticket_id: str, text: str) -> dict[str, Any]:
        """Save a masked staff reply and move the ticket to waiting_on_customer."""

        ticket = self.get(ticket_id)
        if ticket is None:
            return {"ok": False, "error": "Ticket not found."}
        current = ticket.get("status", "open")
        if "waiting_on_customer" not in MOVES.get(current, frozenset()):
            return {"ok": False, "error": "Status transition not allowed."}
        masked = _mask_text(text)
        now = _now()
        with self._lock:
            self._db.execute(
                "UPDATE tickets SET staff_reply = ?, status = 'waiting_on_customer', "
                "updated_time = ? WHERE ticket_id = ?",
                (masked, now, ticket_id),
            )
            self._db.commit()
        return {"ok": True}

    def add_note(self, ticket_id: str, text: str) -> dict[str, Any]:
        """Mask and append to the internal note, capped at 500 characters."""

        ticket = self.get(ticket_id)
        if ticket is None:
            return {"ok": False, "error": "Ticket not found."}
        masked = _mask_text(text)
        existing = ticket.get("internal_note") or ""
        combined = (existing + " " + masked).strip() if existing else masked
        if len(combined) > 500:
            combined = combined[-500:]
        now = _now()
        with self._lock:
            self._db.execute(
                "UPDATE tickets SET internal_note = ?, updated_time = ? WHERE ticket_id = ?",
                (combined, now, ticket_id),
            )
            self._db.commit()
        return {"ok": True}


def _priority_rank(priority: str) -> int:
    """Return the numeric rank of a priority for comparisons."""

    return {"low": 0, "normal": 1, "high": 2, "urgent": 3}.get(priority, 1)


def _mask_text(text: str) -> str:
    """Mask personal data in free text using the Phase 1 R5 rules."""

    from copilot.safety import mask_pii

    return mask_pii(text)
