"""Store data and rules for QuickBasket Support Copilot (R1-R18)."""

import copy
import json
import re
import sqlite3
import threading
from datetime import date
from pathlib import Path
from typing import Any

from copilot.config import store_today
from copilot.safety import mask_pii

_ORDER_ID_PATTERN = re.compile(r"^#?qb[ -]?(\d{4})$", re.IGNORECASE)
_REFUND_REASONS = frozenset(
    {"damaged", "wrong_item", "missing", "expired", "not_working", "changed_mind"}
)
_ALL_CATEGORIES = frozenset({"fresh", "grocery", "household", "electronics"})
_REASON_CATEGORIES: dict[str, frozenset[str]] = {
    "damaged": _ALL_CATEGORIES,
    "wrong_item": _ALL_CATEGORIES,
    "missing": _ALL_CATEGORIES,
    "expired": frozenset({"fresh", "grocery"}),
    "not_working": frozenset({"electronics"}),
    "changed_mind": frozenset({"grocery", "household"}),
}
_FRESH_DAY_LIMIT = 1
_OTHER_DAY_LIMIT = 7
_TICKET_CATEGORIES = frozenset(
    {
        "order_status",
        "refund",
        "delivery_problem",
        "product_question",
        "complaint",
        "other",
    }
)
_TICKET_PRIORITIES = frozenset({"low", "normal", "high", "urgent"})
_TICKET_SUMMARY_MAX = 200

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


def _normalize_sku(sku: str) -> str:
    """Return a SKU normalized for case-insensitive matching."""

    if not isinstance(sku, str):
        return ""
    return sku.strip().upper()


def _normalize_reason(reason: str) -> str:
    """Normalize a refund reason by ignoring case and turning spaces/dashes into underscores."""

    if not isinstance(reason, str):
        return ""
    return re.sub(r"[\s_-]+", "_", reason.strip().lower()).strip("_")


def _refused(message: str) -> dict[str, Any]:
    """Return a standard refused refund-check result."""

    return {"eligible": False, "amount": 0, "message": message}


def _mask_phone(phone: str) -> str:
    """Hide the middle digits of a phone number, keeping the first four and last two."""

    if not isinstance(phone, str):
        return ""

    digits = re.sub(r"\D", "", phone)
    if len(digits) <= 6:
        return "*" * len(digits)

    hidden = "*" * (len(digits) - 6)
    return f"{digits[:4]}-{hidden}{digits[-2:]}"


def normalize_order_id(text: str) -> str | None:
    """Return the canonical order ID like QB-1001, or None if the text is not one."""

    if not isinstance(text, str):
        return None

    match = _ORDER_ID_PATTERN.fullmatch(text.strip())
    if match is None:
        return None

    return f"QB-{match.group(1)}"


class Store:
    """A store session with its own orders, products, tickets and refunds."""

    def __init__(
        self, data_dir: str = "data", today: str | None = None, db_path: str | None = None
    ) -> None:
        base = Path(data_dir)
        self._orders: dict[str, dict[str, Any]] = self._load_orders(base / "orders.json")
        self._products: list[dict[str, Any]] = self._load_products(
            base / "products.json"
        )
        self._products_by_sku: dict[str, dict[str, Any]] = {
            str(product["sku"]).strip().upper(): product for product in self._products
        }

        today_text = store_today() if today is None else today
        self.today = date.fromisoformat(today_text)

        self._tickets: list[dict[str, Any]] = []
        self._refunds: list[dict[str, Any]] = []
        self._refunded_lines: set[tuple[str, str]] = set()
        self._next_ticket = 1
        self._next_refund = 1
        self.db_path = db_path
        self._db: sqlite3.Connection | None = None
        self._db_lock = threading.Lock()
        if db_path:
            self._open_db(db_path)

    def _open_db(self, db_path: str) -> None:
        """Open (or create) the SQLite persistence file and load existing records."""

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
        self._load_from_db()

    def _load_from_db(self) -> None:
        """Load existing tickets, refunds and counters from the SQLite file."""

        assert self._db is not None
        self._tickets = [dict(row) for row in self._db.execute("SELECT * FROM tickets")]
        self._refunds = [dict(row) for row in self._db.execute("SELECT * FROM refunds")]
        for row in self._db.execute("SELECT name, value FROM counters"):
            if row["name"] == "ticket":
                self._next_ticket = int(row["value"])
            elif row["name"] == "refund":
                self._next_refund = int(row["value"])
        for refund in self._refunds:
            key = (str(refund.get("order_id", "")), str(refund.get("sku", "")))
            self._refunded_lines.add(key)

    @staticmethod
    def _load_orders(path: Path) -> dict[str, dict[str, Any]]:
        with path.open(encoding="utf-8") as file:
            raw_orders = json.load(file)

        orders: dict[str, dict[str, Any]] = {}
        for order in raw_orders:
            order_id = normalize_order_id(order["order_id"])
            if order_id is not None:
                orders[order_id] = order
        return orders

    @staticmethod
    def _load_products(path: Path) -> list[dict[str, Any]]:
        with path.open(encoding="utf-8") as file:
            return json.load(file)

    def get_order(self, order_id: str) -> dict[str, Any] | None:
        """Return an order with masked personal data and enriched item lines, or None."""

        canonical_id = normalize_order_id(order_id)
        if canonical_id is None:
            return None

        order = self._orders.get(canonical_id)
        if order is None:
            return None

        items: list[dict[str, Any]] = []
        for item in order["items"]:
            sku = str(item["sku"]).strip().upper()
            product = self._products_by_sku.get(sku, {})
            qty = item["qty"]
            price = item["price"]
            items.append(
                {
                    "sku": sku,
                    "name": product.get("name", ""),
                    "category": product.get("category", ""),
                    "qty": qty,
                    "price": price,
                    "line_total": qty * price,
                }
            )

        note = order.get("note") or ""
        return {
            "order_id": canonical_id,
            "customer_name": order["customer_name"],
            "phone": _mask_phone(order["phone"]),
            "area": order["area"],
            "note": mask_pii(note),
            "status": order["status"],
            "placed_on": order["placed_on"],
            "delivered_on": order.get("delivered_on"),
            "items": items,
            "delivery_fee": order["delivery_fee"],
            "total": order["total"],
        }

    def find_products(self, query: str) -> list[dict[str, Any]]:
        """Return up to five products whose name or SKU contains the query."""

        if not isinstance(query, str):
            return []

        needle = query.strip().lower()
        if not needle:
            return []

        matches: list[dict[str, Any]] = []
        for product in self._products:
            name = str(product.get("name", ""))
            sku = str(product.get("sku", ""))
            if needle in name.lower() or needle in sku.lower():
                matches.append(
                    {
                        "sku": sku,
                        "name": name,
                        "category": product.get("category", ""),
                        "price": product.get("price", 0),
                        "in_stock": bool(product.get("in_stock", False)),
                    }
                )
                if len(matches) == 5:
                    break
        return matches

    def _evaluate_refund(
        self, order_id: str, sku: str, reason: str
    ) -> dict[str, Any]:
        """Shared refund-rule check used by check_refund and issue_refund."""

        canonical_id = normalize_order_id(order_id)
        order = self._orders.get(canonical_id) if canonical_id is not None else None
        normalized_sku = _normalize_sku(sku)
        normalized_reason = _normalize_reason(reason)
        context = {
            "order_id": canonical_id,
            "sku": normalized_sku,
            "reason": normalized_reason,
        }

        if order is None:
            return {**_refused("Order not found."), **context}

        if order.get("status") != "delivered":
            return {
                **_refused("Refund is only possible for delivered orders."),
                **context,
            }

        matching_item = next(
            (
                item
                for item in order["items"]
                if _normalize_sku(item.get("sku", "")) == normalized_sku
            ),
            None,
        )
        if matching_item is None:
            return {
                **_refused("That item is not part of this order."),
                **context,
            }

        if (canonical_id, normalized_sku) in self._refunded_lines:
            return {
                **_refused("This item line has already been refunded."),
                **context,
            }

        if normalized_reason not in _REFUND_REASONS:
            return {
                **_refused(
                    "Reason must be damaged, wrong_item, missing, expired, "
                    "not_working or changed_mind."
                ),
                **context,
            }

        product = self._products_by_sku.get(normalized_sku, {})
        category = str(product.get("category", "")).strip().lower()
        if category not in _REASON_CATEGORIES[normalized_reason]:
            return {
                **_refused("That reason is not valid for this product category."),
                **context,
            }

        delivered_text = order.get("delivered_on")
        if not isinstance(delivered_text, str) or not delivered_text.strip():
            return {**_refused("Order has no valid delivery date."), **context}

        try:
            delivered_on = date.fromisoformat(delivered_text.strip())
        except ValueError:
            return {**_refused("Order has no valid delivery date."), **context}

        if delivered_on > self.today:
            return {
                **_refused("Delivery date is after today and is invalid."),
                **context,
            }

        days_since_delivery = (self.today - delivered_on).days
        day_limit = (
            _FRESH_DAY_LIMIT if category == "fresh" else _OTHER_DAY_LIMIT
        )
        if days_since_delivery > day_limit:
            return {
                **_refused(
                    f"The refund window has passed for this product "
                    f"({day_limit} day(s) from delivery)."
                ),
                **context,
            }

        amount = matching_item["qty"] * matching_item["price"]
        return {
            "eligible": True,
            "amount": amount,
            "message": f"Eligible for a refund of Rs {amount}.",
            **context,
        }

    def check_refund(self, order_id: str, sku: str, reason: str) -> dict[str, Any]:
        """Check whether an order line is eligible for a refund without issuing it."""

        result = self._evaluate_refund(order_id, sku, reason)
        return {
            "eligible": result["eligible"],
            "amount": result["amount"],
            "message": result["message"],
        }

    def issue_refund(
        self, order_id: str, sku: str, reason: str
    ) -> dict[str, Any]:
        """Re-check all refund rules, record a refund and return its number and amount."""

        result = self._evaluate_refund(order_id, sku, reason)
        if not result["eligible"]:
            return {"ok": False, "error": result["message"]}

        with self._db_lock:
            refund_id = f"RF-{self._next_refund:04d}"
            self._next_refund += 1
            refund_record = {
                "refund_id": refund_id,
                "ticket_id": "",
                "customer_id": "",
                "order_id": result["order_id"],
                "sku": result["sku"],
                "amount": result["amount"],
                "reason": result["reason"],
                "line_refunded": 1,
            }
            if self._db is not None:
                self._db.execute(
                    "INSERT INTO refunds "
                    "(refund_id, ticket_id, customer_id, order_id, sku, amount, "
                    "refund_reason, line_refunded) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        refund_record["refund_id"],
                        refund_record["ticket_id"],
                        refund_record["customer_id"],
                        refund_record["order_id"],
                        refund_record["sku"],
                        refund_record["amount"],
                        refund_record["reason"],
                        refund_record["line_refunded"],
                    ),
                )
                self._db.execute(
                    "UPDATE counters SET value = ? WHERE name = 'refund'",
                    (self._next_refund,),
                )
                self._db.commit()
            self._refunds.append(refund_record)
            self._refunded_lines.add((result["order_id"], result["sku"]))
        return {"ok": True, "refund_id": refund_id, "amount": result["amount"]}

    def create_ticket(
        self,
        summary: str,
        category: str,
        priority: str,
        order_id: str | None = None,
    ) -> dict[str, Any]:
        """Validate and save a support ticket, returning its ticket number."""

        if not isinstance(summary, str):
            return {"ok": False, "error": "Summary must be text."}

        trimmed_summary = summary.strip()
        if not trimmed_summary:
            return {"ok": False, "error": "Summary cannot be empty."}
        if len(trimmed_summary) > _TICKET_SUMMARY_MAX:
            return {
                "ok": False,
                "error": f"Summary must be at most {_TICKET_SUMMARY_MAX} characters.",
            }

        if not isinstance(category, str):
            return {"ok": False, "error": "Category must be text."}
        normalized_category = category.strip().lower()
        if normalized_category not in _TICKET_CATEGORIES:
            return {
                "ok": False,
                "error": "Category must be order_status, refund, delivery_problem, "
                "product_question, complaint or other.",
            }

        if not isinstance(priority, str):
            return {"ok": False, "error": "Priority must be text."}
        normalized_priority = priority.strip().lower()
        if normalized_priority not in _TICKET_PRIORITIES:
            return {
                "ok": False,
                "error": "Priority must be low, normal, high or urgent.",
            }

        canonical_order_id: str | None = None
        if order_id is not None:
            canonical_order_id = normalize_order_id(order_id)
            if (
                canonical_order_id is None
                or canonical_order_id not in self._orders
            ):
                return {"ok": False, "error": "Order not found."}

        ticket_id = f"T-{self._next_ticket:04d}"
        self._next_ticket += 1
        ticket_record = {
            "ticket_id": ticket_id,
            "customer_id": "",
            "order_id": canonical_order_id,
            "category": normalized_category,
            "priority": normalized_priority,
            "status": "open",
            "reason": "",
            "summary": trimmed_summary,
            "chat_summary": "",
            "created_time": "",
            "updated_time": "",
            "staff_reply": "",
            "internal_note": "",
            "triage_language": "english",
            "needs_human": 0,
        }
        with self._db_lock:
            if self._db is not None:
                self._db.execute(
                    "INSERT INTO tickets "
                    "(ticket_id, customer_id, order_id, category, priority, status, "
                    "reason, summary, chat_summary, created_time, updated_time, "
                    "staff_reply, internal_note, triage_language, needs_human) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        ticket_record["ticket_id"],
                        ticket_record["customer_id"],
                        ticket_record["order_id"],
                        ticket_record["category"],
                        ticket_record["priority"],
                        ticket_record["status"],
                        ticket_record["reason"],
                        ticket_record["summary"],
                        ticket_record["chat_summary"],
                        ticket_record["created_time"],
                        ticket_record["updated_time"],
                        ticket_record["staff_reply"],
                        ticket_record["internal_note"],
                        ticket_record["triage_language"],
                        ticket_record["needs_human"],
                    ),
                )
                self._db.execute(
                    "UPDATE counters SET value = ? WHERE name = 'ticket'",
                    (self._next_ticket,),
                )
                self._db.commit()
            self._tickets.append(ticket_record)
        return {"ok": True, "ticket_id": ticket_id}

    def list_tickets(self) -> list[dict[str, Any]]:
        """Return copies of all tickets created in this store."""

        return copy.deepcopy(self._tickets)

    def list_refunds(self) -> list[dict[str, Any]]:
        """Return copies of all refunds issued in this store."""

        return copy.deepcopy(self._refunds)
