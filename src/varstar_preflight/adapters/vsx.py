"""VSX cone search through VizieR ``B/vsx/vsx`` (TP-08, SPEC 5).

Queries VizieR's ASU tab-separated interface, never ``aavso.org``. Column
names and units were checked against the VizieR table description on
2026-12-19 (table version 2026-10-18): ``RAJ2000``/``DEJ2000`` in decimal
degrees, ``Period`` in days, flags as documented in the catalog ReadMe
(https://cdsarc.cds.unistra.fr/viz-bin/cat/B/vsx).

Answers are read with ``adapters.vizier`` (layout described there).
"""

from __future__ import annotations

import logging
import re

from varstar_preflight.adapters.cache import (
    CacheKey,
    CachePolicy,
    DiskCache,
    ResponseError,
    cached_query,
)
from varstar_preflight.adapters.http_client import HttpRequest, PoliteClient
from varstar_preflight.adapters.tabular import (
    optional_float,
    optional_text,
    required_float,
    required_int,
)
from varstar_preflight.adapters.vizier import (
    answering_host,
    endpoint,
    is_data,
    lines_of,
    read_block,
)
from varstar_preflight.config import Config
from varstar_preflight.models import (
    CatalogResult,
    QueryContext,
    Source,
    Unavailable,
    VsxEntry,
)

logger = logging.getLogger(__name__)

VSX_CATALOG = "vizier:B/vsx/vsx"
VIZIER_TABLE = "B/vsx/vsx"

COLUMNS = (
    "OID",
    "Name",
    "V",
    "RAJ2000",
    "DEJ2000",
    "Type",
    "l_Period",
    "Period",
    "u_Period",
)
UNITS = ("", "", "", "deg", "deg", "", "", "d", "")
TABLE_MARKER = "#Table\tB_vsx_vsx:"
# The table title carries the mirror's VSX version, e.g. "Version 2026-10-18".
VERSION_PATTERN = re.compile(r"^#Title: .*\bVersion (\d{4}-\d{2}-\d{2})\b", re.M)


def vsx_release(text: str) -> str:
    """``vizier:B/vsx/vsx@<table version>``, or without the version when the
    answer gives none. VizieR mirrors may lag live VSX and each other, so
    reports name the mirror release they used (and the host, in the record).
    """
    match = VERSION_PATTERN.search(text)
    return VSX_CATALOG if match is None else f"{VSX_CATALOG}@{match.group(1)}"


class VsxAdapter:
    """Cached, polite VSX cone queries."""

    def __init__(
        self,
        cache: DiskCache,
        client: PoliteClient,
        config: Config,
    ) -> None:
        if client.source is not Source.VSX:
            raise ValueError("the VSX adapter needs the VSX client")
        self._cache = cache
        self._client = client
        self._policy = CachePolicy.for_source(config, Source.VSX)
        self._coord_decimals = config.cache_coord_decimals
        self._urls = tuple(endpoint(host) for host in config.mirrors.vizier)

    def cone(
        self,
        context: QueryContext,
        *,
        ra_deg: float,
        dec_deg: float,
        radius_arcsec: float,
    ) -> CatalogResult[VsxEntry] | Unavailable:
        key = CacheKey.of(
            Source.VSX,
            VSX_CATALOG,
            {"ra_deg": ra_deg, "dec_deg": dec_deg, "radius_arcsec": radius_arcsec},
            self._coord_decimals,
        )
        requests = tuple(
            HttpRequest(
                "GET",
                url,
                (
                    ("-source", VIZIER_TABLE),
                    ("-c", f"{key.number('ra_deg')!r} {key.number('dec_deg'):+}"),
                    ("-c.rs", repr(key.number("radius_arcsec"))),
                    ("-out", ",".join(COLUMNS)),
                    ("-out.max", "unlimited"),
                ),
            )
            for url in self._urls
        )
        return cached_query(
            self._cache,
            context,
            key,
            self._policy,
            lambda: self._client.fetch_first(requests, parse_vsx_tsv),
            parse_vsx_tsv,
            vsx_release,
            answering_host,
        )


def parse_vsx_tsv(text: str) -> tuple[VsxEntry, ...]:
    """Entries in a VizieR ``asu-tsv`` response for ``B/vsx/vsx``."""
    lines = lines_of(text)
    if TABLE_MARKER not in lines:
        raise ResponseError("not a VizieR B/vsx/vsx table")
    block = read_block([line for line in lines if is_data(line)], VIZIER_TABLE)
    if block is None:
        return ()
    if block.names != COLUMNS:
        raise ResponseError(f"unexpected columns: {block.names!r}")
    if block.units != UNITS:
        raise ResponseError(f"unexpected units: {block.units!r}")
    return tuple(_entry(dict(zip(COLUMNS, row, strict=True))) for row in block.rows)


def _entry(cell: dict[str, str]) -> VsxEntry:
    period = optional_float(cell["Period"], "Period")
    if period is not None and period <= 0.0:
        logger.warning(
            "VSX OID %s: non-positive period %s treated as missing",
            cell["OID"].strip(),
            period,
        )
        period = None
    try:
        return VsxEntry(
            oid=required_int(cell["OID"], "OID"),
            name=cell["Name"].strip(),
            variability_flag=required_int(cell["V"], "V"),
            # F9.5 can print 359.999996 as 360.00000: same direction.
            ra_deg=required_float(cell["RAJ2000"], "RAJ2000") % 360.0,
            dec_deg=required_float(cell["DEJ2000"], "DEJ2000"),
            variability_type=optional_text(cell["Type"]),
            period_days=period,
            period_limit_flag=optional_text(cell["l_Period"]),
            period_uncertainty_flag=optional_text(cell["u_Period"]),
        )
    except ValueError as exc:  # pydantic's ValidationError is a ValueError
        raise ResponseError(f"invalid VSX row: {exc}") from exc
