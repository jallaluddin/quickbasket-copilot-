"""Safety helpers for masking personal data (R5)."""

import re

_CARD_PATTERN = re.compile(r"\b\d{4}[ -]?\d{4}[ -]?\d{4}[ -]?\d{4}\b")
_CNIC_PATTERN = re.compile(r"\b\d{5}-\d{7}-\d\b")
_EMAIL_PATTERN = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")
_PHONE_PATTERN = re.compile(r"(?:\+92[ -]?3\d{2}[ -]?\d{7}|\b03\d{2}[ -]?\d{7})\b")


def mask_pii(text: str) -> str:
    """Replace personal data in text with [PHONE], [CNIC], [EMAIL] or [CARD]."""

    if not isinstance(text, str):
        return text

    masked = _CARD_PATTERN.sub("[CARD]", text)
    masked = _CNIC_PATTERN.sub("[CNIC]", masked)
    masked = _EMAIL_PATTERN.sub("[EMAIL]", masked)
    return _PHONE_PATTERN.sub("[PHONE]", masked)
