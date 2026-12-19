"""VSX cone search through VizieR ``B/vsx/vsx`` (TP-08, SPEC 5).

Queries VizieR's ASU tab-separated interface, never ``aavso.org``. Column
names and units were checked against the VizieR table description on
2026-12-19 (table version 2026-10-18): ``RAJ2000``/``DEJ2000`` in decimal
degrees, ``Period`` in days, flags as documented in the catalog ReadMe
(https://cdsarc.cds.unistra.fr/viz-bin/cat/B/vsx).

Response shape: ``#`` comment lines naming the table, then (only if the cone
holds entries) a header line, a units line, a dashes line and one
tab-separated line per entry. Anything else is ``ResponseError``.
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
VIZIER_ASU_TSV_URL = "https://vizier.cds.unistra.fr/viz-bin/asu-tsv"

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
    """``vizier:B/vsx/vsx@<table version>``, or the bare name if none is given.

    VizieR may lag live VSX, so reports name the mirror release they used.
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
        *,
        url: str = VIZIER_ASU_TSV_URL,
    ) -> None:
        if client.source is not Source.VSX:
            raise ValueError("the VSX adapter needs the VSX client")
        self._cache = cache
        self._client = client
        self._policy = CachePolicy.for_source(config, Source.VSX)
        self._coord_decimals = config.cache_coord_decimals
        self._url = url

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
        params = key.parameters
        request = HttpRequest(
            "GET",
            self._url,
            (
                ("-source", VIZIER_TABLE),
                ("-c", f"{params['ra_deg']!r} {params['dec_deg']:+}"),
                ("-c.rs", repr(params["radius_arcsec"])),
                ("-out", ",".join(COLUMNS)),
                ("-out.max", "unlimited"),
            ),
        )
        return cached_query(
            self._cache,
            context,
            key,
            self._policy,
            lambda: self._client.fetch(request),
            parse_vsx_tsv,
            vsx_release,
            on_unusable=self._client.report_unusable,
        )


def parse_vsx_tsv(text: str) -> tuple[VsxEntry, ...]:
    """Entries in a VizieR ``asu-tsv`` response for ``B/vsx/vsx``."""
    lines = [line.rstrip("\r") for line in text.split("\n")]
    if TABLE_MARKER not in lines:
        raise ResponseError("not a VizieR B/vsx/vsx table")
    data = [line for line in lines if line.strip() and not line.startswith("#")]
    if not data:
        return ()
    if len(data) < 3:
        raise ResponseError("truncated table header")
    header, units, dashes, *rows = data
    if tuple(cell.strip() for cell in header.split("\t")) != COLUMNS:
        raise ResponseError(f"unexpected columns: {header!r}")
    if tuple(cell.strip() for cell in units.split("\t")) != UNITS:
        raise ResponseError(f"unexpected units: {units!r}")
    if set(dashes.replace("\t", "")) != {"-"}:
        raise ResponseError("missing header separator")
    return tuple(_entry(row) for row in rows)


def _entry(row: str) -> VsxEntry:
    cells = row.split("\t")
    if len(cells) != len(COLUMNS):
        raise ResponseError(f"expected {len(COLUMNS)} cells, got {len(cells)}")
    cell = dict(zip(COLUMNS, cells, strict=True))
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
