"""Cell parsing shared by the catalog adapters.

Empty and NaN cells are missing (``None``), never 0 (AGENTS.md). Anything
that is not a number, or is infinite, means the response is not what the
adapter expects: ``ResponseError``, which the cache policy turns into
``BAD_RESPONSE``.
"""

from __future__ import annotations

import math

from varstar_preflight.adapters.cache import ResponseError


def optional_float(cell: str, column: str) -> float | None:
    text = cell.strip()
    if not text:
        return None
    try:
        value = float(text)
    except ValueError as exc:
        raise ResponseError(f"{column}: not a number: {text!r}") from exc
    if math.isnan(value):
        return None
    if math.isinf(value):
        raise ResponseError(f"{column}: infinite value")
    return value


def required_float(cell: str, column: str) -> float:
    value = optional_float(cell, column)
    if value is None:
        raise ResponseError(f"{column}: missing value")
    return value


def required_int(cell: str, column: str) -> int:
    text = cell.strip()
    try:
        return int(text)
    except ValueError as exc:
        raise ResponseError(f"{column}: not an integer: {text!r}") from exc


def optional_text(cell: str) -> str | None:
    text = cell.strip()
    return text or None
