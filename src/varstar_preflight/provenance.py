"""Provenance helpers: tool version, the clock seam, query parameters, citations.

Used by ``varstar_preflight.api`` and the adapters. May import only
``varstar_preflight.models`` and ``varstar_preflight.config``.
"""

from __future__ import annotations

import tomllib
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from importlib import metadata, resources
from types import MappingProxyType

from pydantic import BaseModel, ConfigDict, Field

from varstar_preflight.models import (
    Citation,
    Finding,
    ParameterValue,
    Source,
    require_utc,
    sources_used,
)

CITATIONS_RESOURCE = "citations.toml"


def tool_version() -> str:
    """Version of the installed ``varstar-preflight`` distribution.

    Raises ``RuntimeError`` when the package is not installed: a report without
    a real version could not be reproduced.
    """
    try:
        return metadata.version("varstar-preflight")
    except metadata.PackageNotFoundError as exc:
        raise RuntimeError(
            "varstar-preflight is not installed; run `pip install -e .`"
        ) from exc


def system_now() -> datetime:
    """Current UTC time: the only place the package reads the system clock.

    Everything else receives ``now`` explicitly (AGENTS.md), so tests inject it.
    """
    return datetime.now(UTC)


def resolve_now(now: datetime | None) -> datetime:
    """The injected ``now`` if given (must be UTC), else the system clock."""
    return system_now() if now is None else require_utc(now)


def canonical_parameters(
    parameters: Mapping[str, ParameterValue], coord_decimals: int
) -> dict[str, ParameterValue]:
    """Query parameters in canonical form (SPEC 5): sorted keys, rounded angles.

    Values of keys ending in ``_deg`` are rounded to ``coord_decimals`` places;
    keys ending in ``ra_deg`` are then wrapped into [0, 360). The result is
    both what adapters send and what provenance records, so the two cannot
    disagree, and it is the basis of the cache key (TP-11).
    """
    canonical: dict[str, ParameterValue] = {}
    for key in sorted(parameters):
        value = parameters[key]
        if key.endswith("_deg") and isinstance(value, float):
            value = round(value, coord_decimals)
            if key.endswith("ra_deg"):
                value = round(value % 360.0, coord_decimals)
            value += 0.0  # turn -0.0 into 0.0 so equal positions share a key
        canonical[key] = value
    return canonical


class Acknowledgment(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    verified: bool
    acknowledgment: str = Field(min_length=1)
    # TOML arrays arrive as lists.
    references: tuple[str, ...] = Field(default=(), strict=False)
    terms: str = Field(min_length=1)
    # When the text was read from the provider, and the pages or catalog
    # records it was copied from (SPEC 4).
    retrieved: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    retrieved_from: tuple[str, ...] = Field(min_length=1, strict=False)


def load_acknowledgments() -> Mapping[Source, Acknowledgment]:
    """Packaged acknowledgment text, one entry per ``Source``."""
    text = (
        resources.files("varstar_preflight")
        .joinpath(CITATIONS_RESOURCE)
        .read_text(encoding="utf-8")
    )
    data = tomllib.loads(text)
    if set(data) != {source.value for source in Source}:
        raise ValueError(f"{CITATIONS_RESOURCE} must have exactly one entry per source")
    return MappingProxyType(
        {
            Source(name): Acknowledgment.model_validate(entry)
            for name, entry in data.items()
        }
    )


def citations_for(
    findings: Iterable[Finding], acknowledgments: Mapping[Source, Acknowledgment]
) -> tuple[Citation, ...]:
    """One citation per source whose data any finding used, sorted (SPEC 4)."""
    used = sources_used(findings)
    return tuple(
        Citation(
            source=source,
            acknowledgment=acknowledgments[source].acknowledgment,
            references=acknowledgments[source].references,
            terms=acknowledgments[source].terms,
            retrieved=acknowledgments[source].retrieved,
            retrieved_from=acknowledgments[source].retrieved_from,
        )
        for source in used
    )
