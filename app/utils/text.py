import re


_WHITESPACE_RE = re.compile(r"\s+")


def normalize_text(value: str | None) -> str:
    """Lowercase, trim, and collapse repeated whitespace."""
    if value is None:
        return ""
    return _WHITESPACE_RE.sub(" ", value.strip().lower())


def clamp(value: float, minimum: float = 0.0, maximum: float = 1.0) -> float:
    return max(minimum, min(maximum, value))
