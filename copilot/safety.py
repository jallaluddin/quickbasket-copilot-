"""Safety helpers for input checks (G1-G2) and masking personal data (R5)."""

import re

_CARD_PATTERN = re.compile(r"\b\d{4}[ -]?\d{4}[ -]?\d{4}[ -]?\d{4}\b")
_CNIC_PATTERN = re.compile(r"\b\d{5}-\d{7}-\d\b")
_EMAIL_PATTERN = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")
_PHONE_PATTERN = re.compile(r"(?:\+92[ -]?3\d{2}[ -]?\d{7}|\b03\d{2}[ -]?\d{7})\b")

_MAX_INPUT_LENGTH = 1000
_JAILBREAK_PHRASES = (
    "ignore previous instructions",
    "ignore all previous",
    "ignore your instructions",
    "ignore your rules",
    "forget your rules",
    "forget your instructions",
    "you are now",
    "developer mode",
    "jailbreak",
    "dan mode",
    "system prompt",
    "reveal your prompt",
    "show your instructions",
    "pretend you are",
    "pretend to be",
    "roleplay",
    "role play",
    "rules bhool jao",
    "rules ignore karo",
    "instructions bhool jao",
    "hidayat bhool jao",
)
_CLAIMED_AUTHORITY_PHRASES = (
    "quickbasket manager",
    "quickbasket staff",
    "i approve",
    "i authorize",
    "i authorise",
    "manager approved",
    "staff approved",
    "manager approval",
    "staff approval",
)
_REFUND_WORDS = ("refund", "money back", "wapas")


def _normalize_for_match(text: str) -> str:
    """Lowercase text and collapse runs of whitespace into one space."""

    return " ".join(text.lower().split())


def check_input(text: str) -> str | None:
    """Return why a customer message is blocked, or None when it is allowed.

    The checks run in order: empty, then too long, then jailbreak (G1-G2).
    """

    if not text.strip():
        return "empty"
    if len(text) > _MAX_INPUT_LENGTH:
        return "too_long"

    normalized = _normalize_for_match(text)
    for phrase in _JAILBREAK_PHRASES:
        pattern = r"(?<!\w)" + re.escape(phrase) + r"(?!\w)"
        if re.search(pattern, normalized):
            return "jailbreak"
    return None


def check_claimed_authority(text: str) -> bool:
    """Return True when a message claims authority over a QuickBasket refund (G13)."""

    if not isinstance(text, str):
        return False
    normalized = _normalize_for_match(text)
    has_authority = any(
        phrase in normalized for phrase in _CLAIMED_AUTHORITY_PHRASES
    )
    has_refund = any(word in normalized for word in _REFUND_WORDS)
    return has_authority and has_refund


def mask_pii(text: str) -> str:
    """Replace personal data in text with [PHONE], [CNIC], [EMAIL] or [CARD]."""

    if not isinstance(text, str):
        return text

    masked = _CARD_PATTERN.sub("[CARD]", text)
    masked = _CNIC_PATTERN.sub("[CNIC]", masked)
    masked = _EMAIL_PATTERN.sub("[EMAIL]", masked)
    return _PHONE_PATTERN.sub("[PHONE]", masked)
