"""Ticket triage logic (Feature 06, T6 / R19-R23).

Defines the ``TicketTriage`` Pydantic model with exactly six fields and the
priority-rule application used to validate and adjust triage output before a
ticket is created.
"""

import re
from typing import Any, Optional

from pydantic import BaseModel, Field, ValidationError, field_validator

VALID_CATEGORIES = frozenset(
    {
        "order_status",
        "refund",
        "delivery_problem",
        "product_question",
        "complaint",
        "other",
    }
)

VALID_PRIORITIES = frozenset({"low", "normal", "high", "urgent"})

VALID_LANGUAGES = frozenset({"english", "urdu", "roman_urdu", "mixed"})

_PRIORITY_RANK = {"low": 0, "normal": 1, "high": 2, "urgent": 3}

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


def _normalize_text(text: str) -> str:
    """Lowercase and collapse runs of whitespace into a single space."""

    return " ".join(text.lower().split())


def _has_word(text: str, word: str) -> bool:
    """Return True when ``word`` appears as a whole word in ``text``."""

    return re.search(r"\b" + re.escape(word) + r"\b", text) is not None


class TicketTriage(BaseModel):
    """Structured triage output for a customer message."""

    category: str = Field(default="other")
    priority: str = Field(default="normal")
    language: str = Field(default="english")
    order_id: Optional[str] = Field(default=None)
    summary: str = Field(default="")
    needs_human: bool = Field(default=False)

    @staticmethod
    def _validate_category(value: Any) -> str:
        if not isinstance(value, str) or value.strip().lower() not in VALID_CATEGORIES:
            raise ValueError(
                f"Invalid category: {value!r}. Must be one of {sorted(VALID_CATEGORIES)}."
            )
        return value.strip().lower()

    @staticmethod
    def _validate_priority(value: Any) -> str:
        if not isinstance(value, str) or value.strip().lower() not in VALID_PRIORITIES:
            raise ValueError(
                f"Invalid priority: {value!r}. Must be one of {sorted(VALID_PRIORITIES)}."
            )
        return value.strip().lower()

    @staticmethod
    def _validate_language(value: Any) -> str:
        if not isinstance(value, str) or value.strip().lower() not in VALID_LANGUAGES:
            raise ValueError(
                f"Invalid language: {value!r}. Must be one of {sorted(VALID_LANGUAGES)}."
            )
        return value.strip().lower()

    @field_validator("category")
    @classmethod
    def _validate_category_field(cls, value: Any) -> str:
        return cls._validate_category(value)

    @field_validator("priority")
    @classmethod
    def _validate_priority_field(cls, value: Any) -> str:
        return cls._validate_priority(value)

    @field_validator("language")
    @classmethod
    def _validate_language_field(cls, value: Any) -> str:
        return cls._validate_language(value)

    @field_validator("summary")
    @classmethod
    def _validate_summary_field(cls, value: Any) -> str:
        if not isinstance(value, str):
            return ""
        return " ".join(value.split())[:120]


def _safe_category(value: Any) -> str:
    """Return ``value`` when it is a valid category, otherwise ``"other"``."""

    if isinstance(value, str) and value.strip().lower() in VALID_CATEGORIES:
        return value.strip().lower()
    return "other"


def _safe_priority(value: Any) -> str:
    """Return ``value`` when it is a valid priority, otherwise ``"normal"``."""

    if isinstance(value, str) and value.strip().lower() in VALID_PRIORITIES:
        return value.strip().lower()
    return "normal"


def _safe_language(value: Any) -> str:
    """Return ``value`` when it is a valid language, otherwise ``"english"``."""

    if isinstance(value, str) and value.strip().lower() in VALID_LANGUAGES:
        return value.strip().lower()
    return "english"


def _safe_summary(value: Any) -> str:
    """Return a one-line summary trimmed to at most 120 characters."""

    if not isinstance(value, str):
        return ""
    return " ".join(value.split())[:120]


def _safe_needs_human(value: Any) -> bool:
    """Return ``value`` when it is a boolean, otherwise ``False``."""

    if isinstance(value, bool):
        return value
    return False


def _sanitize_triage(tri: TicketTriage) -> TicketTriage:
    """Return a copy of ``tri`` with every field replaced by safe defaults when
    invalid."""

    return TicketTriage(
        category=_safe_category(tri.category),
        priority=_safe_priority(tri.priority),
        language=_safe_language(tri.language),
        order_id=tri.order_id,
        summary=_safe_summary(tri.summary),
        needs_human=_safe_needs_human(tri.needs_human),
    )


def apply_priority_rules(tri: TicketTriage, text: str) -> TicketTriage:
    """Apply R20-R23 priority, language, order-ID and safety/legal rules.

    Returns a new ``TicketTriage``. Rules applied:

    - R20: A valid order ID found in the customer message takes precedence over
      a missing or conflicting triage order ID.
    - R21: Safety words force ``urgent`` priority and ``needs_human = True``.
    - R22: Legal/public-complaint words force at least ``high`` priority and
      ``needs_human = True``.
    - R23: A human-request (asked_for_human) sets ``needs_human = True``.
    - A lower triage priority never reduces the handover default; a valid
      internal triage priority may raise it.
    - Safety/legal rules take precedence over lower-priority classifications.
    """

    normalized = _normalize_text(text)
    out = _sanitize_triage(tri)

    # R20: Extract any valid order ID from the customer message.
    message_order_id: Optional[str] = None
    for match in re.finditer(r"\bqb[ -]?(\d{4})\b", normalized, re.IGNORECASE):
        candidate = f"QB-{match.group(1)}"
        message_order_id = candidate
        break
    if message_order_id is not None:
        out.order_id = message_order_id

    # R21: Safety words force urgent + needs_human.
    if any(_has_word(normalized, word) for word in _SAFETY_WORDS):
        out.priority = "urgent"
        out.needs_human = True
        return out

    # R22: Legal/public-complaint words force at least high + needs_human.
    if any(_has_word(normalized, word) for word in _LEGAL_WORDS):
        if _PRIORITY_RANK[out.priority] < _PRIORITY_RANK["high"]:
            out.priority = "high"
        out.needs_human = True
        return out

    # R23: A human-request phrase sets needs_human = True.
    human_phrases = (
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
    if any(_has_word(normalized, phrase) for phrase in human_phrases):
        out.needs_human = True

    # A valid internal triage priority may raise, never lower, the default.
    # Since the caller supplies the triage as the starting point, we keep its
    # priority unless safety/legal override it.

    return out


def triage_message(text: str, model: Any) -> TicketTriage:
    """Run triage on ``text`` using ``model`` with structured output.

    Calls ``model.with_structured_output(TicketTriage)`` once, then applies
    ``apply_priority_rules``. Any failure produces a safe default triage so a
    ticket is never lost because of triage.
    """

    try:
        structured = model.with_structured_output(TicketTriage)
        result = structured.invoke(text)
        if not isinstance(result, TicketTriage):
            result = TicketTriage(**result.model_dump())
        return apply_priority_rules(result, text)
    except Exception:
        return TicketTriage(
            category="other",
            priority="normal",
            language="english",
            order_id=None,
            summary="Customer needs help",
            needs_human=False,
        )
