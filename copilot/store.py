"""Store data and rules for QuickBasket Support Copilot (R1-R18)."""

import copy
import json
import re
from datetime import date
from pathlib import Path
from typing import Any

from copilot.config import store_today
from copilot.safety import mask_pii

_ORDER_ID_PATTERN = re.compile(r"^#?qb[ -]?(\d{4})$", re.IGNORECASE)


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

    def __init__(self, data_dir: str = "data", today: str | None = None) -> None:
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

    def list_tickets(self) -> list[dict[str, Any]]:
        """Return copies of all tickets created in this store."""

        return copy.deepcopy(self._tickets)

    def list_refunds(self) -> list[dict[str, Any]]:
        """Return copies of all refunds issued in this store."""

        return copy.deepcopy(self._refunds)
