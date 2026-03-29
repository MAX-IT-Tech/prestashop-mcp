"""Helpers to make SQLite FTS5 user queries safer."""

import re

FTS_OPERATORS = {"AND", "OR", "NOT"}
WORD_RE = re.compile(r"\w+", flags=re.UNICODE)
RISKY_TOKEN_RE = re.compile(r"[.\-:/@\\*]")


def _is_wrapped_phrase(token: str) -> bool:
    return len(token) >= 2 and token.startswith('"') and token.endswith('"')


def _escape_phrase(token: str) -> str:
    escaped = token.replace('"', '""')
    return f'"{escaped}"'


def normalize_fts_query(query: str) -> str:
    """Normalize a user query while preserving valid FTS intent when possible."""
    parts = query.strip().split()
    if not parts:
        return ""

    normalized: list[str] = []
    for token in parts:
        stripped = token.strip()
        if not stripped:
            continue

        upper = stripped.upper()
        if upper in FTS_OPERATORS:
            normalized.append(upper)
            continue

        if _is_wrapped_phrase(stripped):
            normalized.append(stripped)
            continue

        if RISKY_TOKEN_RE.search(stripped):
            normalized.append(_escape_phrase(stripped))
            continue

        normalized.append(stripped)

    return " ".join(normalized)


def build_fallback_fts_query(query: str) -> str:
    """Build a conservative query that avoids FTS syntax errors."""
    terms: list[str] = []
    for raw in WORD_RE.findall(query):
        lowered = raw.lower()
        if lowered in {"and", "or", "not"}:
            # Keep as plain search term, not FTS operator.
            terms.append(f'"{lowered}"')
        else:
            terms.append(lowered)

    return " ".join(terms)
