"""Known-variable catalogs on VizieR, in one cone query (SPEC 3.2 #7, TP-45).

One VizieR ``asu-tsv`` request covers all four tables, so each audit sends
VizieR one request for them, at the same mirrors as VSX. Response format,
column names and units were checked against the CfA and IDIA mirrors on
2026-12-23: ``#`` comment lines, then per table a ``#Table`` line and, only
if the cone holds entries, a header line, a units line, a dashes line and one
tab-separated line per entry. Every table's ``#Table`` line is present even
when the cone holds nothing; a missing one is ``ResponseError``.

Each table returns the requested columns it has, in its own order, so
columns are read by name. ``_RAJ2000``/``_DEJ2000`` are computed by VizieR
(J2000 equinox, at the catalog's own epoch: J2016 for Gaia DR3).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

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
)
from varstar_preflight.adapters.vsx import SERVER_PATTERN, endpoint
from varstar_preflight.config import KNOWN_HOSTS, Config
from varstar_preflight.models import (
    CatalogResult,
    KnownVariable,
    QueryContext,
    Source,
    Unavailable,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Table:
    """One catalog table: its VizieR name and the columns read from it."""

    name: str  # e.g. "I/358/vclassre"
    id_column: str
    type_column: str
    period_column: str | None  # None: the table gives no single period
    extra_columns: tuple[str, ...] = ()  # requested for another table, ignored

    @property
    def marker(self) -> str:
        return "#Table\t" + self.name.replace("/", "_") + ":"

    @property
    def columns(self) -> frozenset[str]:
        """The header this table returns for ``OUT_COLUMNS``."""
        own = {"_RAJ2000", "_DEJ2000", self.id_column, self.type_column}
        if self.period_column is not None:
            own.add(self.period_column)
        return frozenset(own | set(self.extra_columns))


# Licences confirmed 2026-12-23 (DATA_SOURCES.md). ATLAS gives three periods
# (two Fourier fits and a periodogram), so none is taken as the period.
TABLES = (
    Table("I/358/vclassre", "Source", "Class", None),
    Table("J/ApJS/249/18/table2", "ID", "Type", "Per"),
    Table("J/AJ/156/241/table4", "ATOID", "Class", None),
    Table("II/366/catv2021", "ASASSN-V", "Type", "Per", extra_columns=("ID",)),
)
OUT_COLUMNS = (
    "_RAJ",
    "_DEJ",
    "Source",
    "Class",
    "ID",
    "Per",
    "Type",
    "ATOID",
    "ASASSN-V",
)
UNITS = {"_RAJ2000": "deg", "_DEJ2000": "deg", "Per": "d"}
CATALOG = "vizier:" + "+".join(table.name for table in TABLES)


def known_variables_release(text: str, host: str | None = None) -> str:
    """``vizier:<tables> (<mirror>)``: the published catalogs do not change,
    so only the answering mirror is added, when the answer names it."""
    server = SERVER_PATTERN.search(text)
    if server is not None and server.group(1) in KNOWN_HOSTS["vizier"]:
        return f"{CATALOG} ({server.group(1)})"
    return CATALOG


class KnownVariablesAdapter:
    """Cached, polite cone queries of the known-variable catalogs."""

    def __init__(self, cache: DiskCache, client: PoliteClient, config: Config) -> None:
        if client.source is not Source.KNOWN_VARIABLES:
            raise ValueError("the known-variables adapter needs its own client")
        self._cache = cache
        self._client = client
        self._policy = CachePolicy.for_source(config, Source.KNOWN_VARIABLES)
        self._coord_decimals = config.cache_coord_decimals
        self._urls = tuple(endpoint(host) for host in config.mirrors.vizier)

    def cone(
        self,
        context: QueryContext,
        *,
        ra_deg: float,
        dec_deg: float,
        radius_arcsec: float,
    ) -> CatalogResult[KnownVariable] | Unavailable:
        key = CacheKey.of(
            Source.KNOWN_VARIABLES,
            CATALOG,
            {"ra_deg": ra_deg, "dec_deg": dec_deg, "radius_arcsec": radius_arcsec},
            self._coord_decimals,
        )
        requests = tuple(
            HttpRequest(
                "GET",
                url,
                (
                    ("-source", " ".join(table.name for table in TABLES)),
                    ("-c", f"{key.number('ra_deg')!r} {key.number('dec_deg'):+}"),
                    ("-c.rs", repr(key.number("radius_arcsec"))),
                    ("-out", ",".join(OUT_COLUMNS)),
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
            lambda: self._client.fetch_first(requests, parse_known_variables_tsv),
            parse_known_variables_tsv,
            known_variables_release,
        )


def parse_known_variables_tsv(text: str) -> tuple[KnownVariable, ...]:
    """Entries of every table in a VizieR ``asu-tsv`` answer, table by table."""
    blocks: dict[str, list[str]] = {}
    current: list[str] | None = None
    for raw in text.split("\n"):
        line = raw.rstrip("\r")
        if line.startswith("#Table\t"):
            current = blocks.setdefault(line, [])
        elif line.strip() and not line.startswith("#"):
            if current is None:
                raise ResponseError("data before the first table")
            current.append(line)
    entries: list[KnownVariable] = []
    for table in TABLES:
        if table.marker not in blocks:
            raise ResponseError(f"the answer has no {table.name} table")
        entries.extend(_table_entries(table, blocks[table.marker]))
    return tuple(entries)


def _table_entries(table: Table, data: list[str]) -> list[KnownVariable]:
    if not data:
        return []
    if len(data) < 3:
        raise ResponseError(f"{table.name}: truncated table header")
    header, units, dashes, *rows = data
    names = [cell.strip() for cell in header.split("\t")]
    if len(set(names)) != len(names) or set(names) != table.columns:
        raise ResponseError(f"{table.name}: unexpected columns {header!r}")
    unit_of = dict(
        zip(names, (cell.strip() for cell in units.split("\t")), strict=False)
    )
    for column, unit in UNITS.items():
        if column in unit_of and unit_of[column] != unit:
            raise ResponseError(f"{table.name}: {column} is not in {unit}")
    if set(dashes.replace("\t", "")) != {"-"}:
        raise ResponseError(f"{table.name}: missing header separator")
    return [_entry(table, names, row) for row in rows]


def _entry(table: Table, names: list[str], row: str) -> KnownVariable:
    cells = row.split("\t")
    if len(cells) != len(names):
        raise ResponseError(
            f"{table.name}: expected {len(names)} cells, got {len(cells)}"
        )
    cell = dict(zip(names, cells, strict=True))
    name = optional_text(cell[table.id_column])
    if name is None:
        raise ResponseError(f"{table.name}: entry without {table.id_column}")
    ra = required_float(cell["_RAJ2000"], "_RAJ2000")
    dec = required_float(cell["_DEJ2000"], "_DEJ2000")
    period = None
    if table.period_column is not None:
        period = optional_float(cell[table.period_column], table.period_column)
        if period is not None and period <= 0.0:
            logger.warning(
                "%s %s: non-positive period %s treated as missing",
                table.name,
                name,
                period,
            )
            period = None
    try:
        return KnownVariable(
            catalog=table.name,
            name=name,
            ra_deg=ra % 360.0,
            dec_deg=dec,
            variability_type=optional_text(cell[table.type_column]),
            period_days=period,
        )
    except ValueError as exc:  # pydantic's ValidationError is a ValueError
        raise ResponseError(f"invalid {table.name} row: {exc}") from exc
