"""Store data and rules for QuickBasket Support Copilot (R1-R18)."""

import copy
import json
import re
from datetime import date
from pathlib import Path
from typing import Any

from copilot.config import store_today

_ORDER_ID_PATTERN = re.compile(r"^#?qb[ -]?(\d{4})$", re.IGNORECASE)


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

    def __init__(self, data_dir: str = "data", today: str | None = None) -> None:
        base = Path(data_dir)
        self._orders: dict[str, dict[str, Any]] = self._load_orders(base / "orders.json")
        self._products: list[dict[str, Any]] = self._load_products(
            base / "products.json"
        )

        today_text = store_today() if today is None else today
        self.today = date.fromisoformat(today_text)

        self._tickets: list[dict[str, Any]] = []
        self._refunds: list[dict[str, Any]] = []
        self._refunded_lines: set[tuple[str, str]] = set()
        self._next_ticket = 1
        self._next_refund = 1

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

    def list_tickets(self) -> list[dict[str, Any]]:
        """Return copies of all tickets created in this store."""

        return copy.deepcopy(self._tickets)

    def list_refunds(self) -> list[dict[str, Any]]:
        """Return copies of all refunds issued in this store."""

        return copy.deepcopy(self._refunds)
