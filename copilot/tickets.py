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

from copilot.safety import mask_pii
from copilot.store import normalize_order_id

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

_REFUND_SUMMARY = "Your refund request requires staff review."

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
    needs_human INTEGER DEFAULT 0,
    refund_sku TEXT,
    refund_amount INTEGER,
    refund_reason TEXT,
    refund_id TEXT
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


def _truncate_text(text: str, max_chars: int, keep_end: bool = True) -> str:
    """Truncate text to max_chars without cutting masking labels in half.

    When ``keep_end`` is True, the newest (end) information is retained and
    older content at the front is removed. When False, the beginning is
    retained and content at the end is removed.
    """

    if len(text) <= max_chars:
        return text
    if keep_end:
        start = len(text) - max_chars
        for label in ("[PHONE]", "[CNIC]", "[EMAIL]", "[CARD]"):
            search_from = max(0, start - len(label))
            pos = text.find(label, search_from)
            while pos != -1 and pos < start:
                if pos + len(label) > start:
                    start = pos + len(label)
                    break
                pos = text.find(label, pos + 1)
        return text[start:]
    end = max_chars
    for label in ("[PHONE]", "[CNIC]", "[EMAIL]", "[CARD]"):
        pos = text.find(label, 0, end)
        while pos != -1:
            if pos + len(label) > end:
                end = pos
                break
            pos = text.find(label, pos + 1, end)
    return text[:end]


class TicketDesk:
    """SQLite-backed ticket desk with separate ticket and refund numbering."""

    def __init__(
        self,
        db_path: str = ":memory:",
        store: Any = None,
        customers: dict[str, dict[str, Any]] | None = None,
    ) -> None:
        self.db_path = db_path
        self._lock = threading.Lock()
        self._db = sqlite3.connect(db_path, check_same_thread=False, timeout=30.0)
        self._db.row_factory = sqlite3.Row
        self._db.executescript(_TICKET_TABLE)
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
        if store is None:
            from copilot.store import Store

            self._store = Store(data_dir="data")
        else:
            self._store = store
        if customers is None:
            from copilot.customer_agent import load_customers
            from pathlib import Path

            self._customers = load_customers(str(Path("data") / "customers.json"))
        else:
            self._customers = customers

    def _own_order_ids(self, customer_id: str) -> set[str]:
        """Return normalized order IDs owned by the given customer."""

        if not self._customers:
            return set()
        record = self._customers.get(customer_id)
        if not isinstance(record, dict):
            return set()
        raw_ids = record.get("order_ids") or []
        owned: set[str] = set()
        if isinstance(raw_ids, list):
            for value in raw_ids:
                canonical = normalize_order_id(value) if isinstance(value, str) else None
                if canonical is not None:
                    owned.add(canonical)
        return owned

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

        # Validate order ID when supplied.
        canonical_order_id: str | None = None
        if order_id is not None and str(order_id).strip():
            canonical_order_id = normalize_order_id(str(order_id).strip())
            if canonical_order_id is None:
                return {"ok": False, "error": "Invalid order ID format."}
            if self._store.get_order(canonical_order_id) is None:
                return {"ok": False, "error": "Order not found."}

        # Refund tickets require a valid customer-owned order ID.
        if reason == "refund_review":
            if canonical_order_id is None:
                return {"ok": False, "error": "Refund ticket requires a valid order ID."}
            owned = self._own_order_ids(customer_id)
            if canonical_order_id not in owned:
                return {"ok": False, "error": "Order does not belong to this customer."}

        default_priority = REASONS.get(reason, "normal")
        chosen_priority = default_priority
        if isinstance(priority, str) and priority.strip().lower() in _VALID_PRIORITIES:
            candidate = priority.strip().lower()
            if _priority_rank(candidate) > _priority_rank(default_priority):
                chosen_priority = candidate

        # Mask and cap the chat summary at 500 characters, keeping the
        # beginning where personal-data labels typically appear.
        masked_chat_summary = _truncate_text(mask_pii(chat_summary), 500, keep_end=False)

        # Refund-review tickets use a generic customer-visible summary.
        final_summary = trimmed_summary
        if reason == "refund_review":
            final_summary = _REFUND_SUMMARY

        # Needs human: asked_for_human, safety and legal always require it.
        needs_human = reason in ("asked_for_human", "safety", "legal")

        now = _now()
        with self._lock:
            # --- Duplicate detection (T7) ---
            existing_ticket_id: str | None = None
            if reason == "refund_review" and refund is not None:
                # Refund duplicate: same customer + order + SKU (case-insensitive)
                sku_normalized = str(refund.get("sku", "")).strip().upper()
                row = self._db.execute(
                    """
                    SELECT ticket_id FROM tickets
                    WHERE customer_id = ? AND order_id = ?
                      AND UPPER(refund_sku) = ?
                      AND status NOT IN ('resolved', 'closed')
                    """,
                    (customer_id, canonical_order_id, sku_normalized),
                ).fetchone()
                if row is not None:
                    existing_ticket_id = str(row["ticket_id"])
            elif canonical_order_id is not None:
                # Ordinary ticket with order ID: same customer + order
                row = self._db.execute(
                    """
                    SELECT ticket_id FROM tickets
                    WHERE customer_id = ? AND order_id = ?
                      AND status NOT IN ('resolved', 'closed')
                    """,
                    (customer_id, canonical_order_id),
                ).fetchone()
                if row is not None:
                    existing_ticket_id = str(row["ticket_id"])
            else:
                # Ordinary ticket without order: same customer + reason
                row = self._db.execute(
                    """
                    SELECT ticket_id FROM tickets
                    WHERE customer_id = ? AND order_id IS NULL AND reason = ?
                      AND status NOT IN ('resolved', 'closed')
                    """,
                    (customer_id, reason),
                ).fetchone()
                if row is not None:
                    existing_ticket_id = str(row["ticket_id"])

            if existing_ticket_id is not None:
                # Add a masked internal note to the existing ticket (T7).
                existing = self.get(existing_ticket_id)
                note_parts: list[str] = []
                if summary and summary.strip():
                    note_parts.append(f"Duplicate request: {mask_pii(summary.strip())}")
                if chat_summary and chat_summary.strip():
                    note_parts.append(mask_pii(chat_summary.strip()))
                if note_parts:
                    note_text = " | ".join(note_parts)
                    existing_note = existing.get("internal_note") or "" if existing else ""
                    combined = (existing_note + " " + note_text).strip() if existing_note else note_text
                    combined = _truncate_text(combined, 500)
                    note_now = _now()
                    self._db.execute(
                        "UPDATE tickets SET internal_note = ?, updated_time = ? WHERE ticket_id = ?",
                        (combined, note_now, existing_ticket_id),
                    )
                    self._db.commit()
                return {
                    "ok": True,
                    "ticket_id": existing_ticket_id,
                    "status": existing["status"] if existing else "open",
                    "existing": True,
                }

            # --- Create new ticket ---
            ticket_id = f"T-{self._next_ticket:04d}"
            self._next_ticket += 1
            refund_sku = None
            refund_amount = None
            refund_reason = None
            if refund is not None and reason == "refund_review":
                refund_sku = str(refund.get("sku", ""))
                refund_amount = int(refund.get("amount", 0))
                refund_reason = str(refund.get("refund_reason", ""))
            self._db.execute(
                "INSERT INTO tickets "
                "(ticket_id, customer_id, order_id, category, priority, status, "
                "reason, summary, chat_summary, created_time, updated_time, "
                "staff_reply, internal_note, triage_language, needs_human, "
                "refund_sku, refund_amount, refund_reason, refund_id) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    ticket_id,
                    customer_id,
                    canonical_order_id,
                    normalized_category,
                    chosen_priority,
                    "open",
                    reason,
                    final_summary,
                    masked_chat_summary,
                    now,
                    now,
                    "",
                    "",
                    "english",
                    1 if needs_human else 0,
                    refund_sku,
                    refund_amount,
                    refund_reason,
                    None,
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
            "SELECT * FROM tickets WHERE ticket_id = ?",
            (ticket_id,),
        ).fetchone()
        if row is None:
            return None
        ticket = dict(row)
        ticket["needs_human"] = bool(ticket.get("needs_human"))
        return ticket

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
        masked = mask_pii(text)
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
        masked = mask_pii(text)
        existing = ticket.get("internal_note") or ""
        combined = (existing + " " + masked).strip() if existing else masked
        combined = _truncate_text(combined, 500)
        now = _now()
        with self._lock:
            self._db.execute(
                "UPDATE tickets SET internal_note = ?, updated_time = ? WHERE ticket_id = ?",
                (combined, now, ticket_id),
            )
            self._db.commit()
        return {"ok": True}


def approve_refund_ticket(
    desk: Any, store: Any, ticket_id: str
) -> dict[str, Any]:
    """Approve a refund ticket after rechecking all refund rules.

    Rechecks all R7-R13 refund rules through ``store.issue_refund``. On
    success, pays the refund, records the refund ID, and resolves the ticket.
    On failure, returns an error and nothing is paid or changed.
    """

    ticket = desk.get(ticket_id)
    if ticket is None:
        return {"ok": False, "error": "Ticket not found."}

    sku = ticket.get("refund_sku")
    amount = ticket.get("refund_amount")
    refund_reason = ticket.get("refund_reason")
    order_id = ticket.get("order_id")
    customer_id = ticket.get("customer_id")

    if not sku or not order_id or not refund_reason:
        return {"ok": False, "error": "Not a refund ticket."}

    # Recheck all refund rules through the store.
    result = store.issue_refund(order_id, sku, refund_reason)
    if not result.get("ok"):
        return {"ok": False, "error": result.get("error", "Refund is not eligible.")}

    refund_id = str(result["refund_id"])
    paid_amount = int(result["amount"])

    # Record the refund ID on the ticket and resolve it.
    now = _now()
    with desk._lock:
        desk._db.execute(
            "UPDATE tickets SET refund_id = ?, status = 'resolved', "
            "updated_time = ?, staff_reply = ? WHERE ticket_id = ?",
            (
                refund_id,
                now,
                "Refund approved and paid.",
                ticket_id,
            ),
        )
        desk._db.commit()

    return {"ok": True, "refund_id": refund_id, "amount": paid_amount}


def reject_refund_ticket(
    desk: Any, ticket_id: str, reason: str
) -> dict[str, Any]:
    """Reject a refund ticket with a required reason.

    Masks the reason, saves it as the staff reply, and resolves the ticket.
    Refuses an empty reason without changes.
    """

    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("Rejection reason is required.")

    ticket = desk.get(ticket_id)
    if ticket is None:
        raise ValueError("Ticket not found.")

    masked_reason = mask_pii(reason.strip())
    now = _now()
    with desk._lock:
        desk._db.execute(
            "UPDATE tickets SET staff_reply = ?, status = 'resolved', "
            "updated_time = ? WHERE ticket_id = ?",
            (masked_reason, now, ticket_id),
        )
        desk._db.commit()

    return {"ok": True, "ticket_id": ticket_id, "status": "resolved"}


def _priority_rank(priority: str) -> int:
    """Return the numeric rank of a priority for comparisons."""

    return {"low": 0, "normal": 1, "high": 2, "urgent": 3}.get(priority, 1)
