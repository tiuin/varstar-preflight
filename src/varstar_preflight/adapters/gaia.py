"""Gaia cone search, from the hosts in ``mirrors.gaia`` (TP-09, TP-57, SPEC 5).

Two query forms, both checked live on 2026-12-23:

- **TAP** (the ESA Gaia archive, and IRSA): synchronous ADQL, CSV output.
  ESA's table and column names were checked against DR3 on 2026-12-19 and
  found identical (names, units, types) in DR4's ``gaiadr4.gaia_source``;
  IRSA serves DR3 as ``gaia_dr3_source`` with the same columns. ``ra``/``dec``
  are in degrees at ``ref_epoch`` (Julian year, TCB), ``pmra``
  (mu_alpha* = mu_alpha cos dec) and ``pmdec`` in mas/yr, ``parallax`` in
  mas; proper motion and parallax are empty for 2-parameter solutions. DR3
  data model:
  https://gea.esac.esa.int/archive/documentation/GDR3/Gaia_archive/chap_datamodel/sec_dm_main_source_catalogue/ssec_dm_gaia_source.html
- **VizieR** (CfA and IDIA): ``asu-tsv`` on ``I/355/gaiadr3``, VizieR's copy
  of DR3, whose cone search uses the same Ep=2016.0 positions. ``RA_ICRS``,
  ``DE_ICRS`` (Ep=2016.0, so ``ref_epoch`` is 2016.0, checked in the column
  description), ``pmRA``, ``pmDE``, ``Plx``, ``Gmag``.

IRSA and VizieR round proper motion to 0.001 mas/yr and parallax to
0.0001 mas, and positions to 1e-11 deg: far below Gaia's own errors and
anything a check uses (SPEC 5). Only the ESA archive serves DR4, which is
experimental while ESA is still updating it (``EXPERIMENTAL_GAIA_RELEASES``,
BACKLOG TP-09).

Every host counts against its own service's limits (``SERVICE_OF_HOST``).
The release string names the host for any host but the ESA archive, e.g.
``gaiadr3 (vizier.cfa.harvard.edu)``, since values differ in the last digits.
"""

from __future__ import annotations

import csv
from collections.abc import Iterable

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
    required_float,
    required_int,
)
from varstar_preflight.adapters.vsx import SERVER_PATTERN, VIZIER_ASU_TSV_PATH
from varstar_preflight.config import KNOWN_HOSTS, SERVICE_OF_HOST, Config
from varstar_preflight.models import (
    CatalogResult,
    GaiaRelease,
    GaiaSource,
    QueryContext,
    Source,
    Unavailable,
)

ESA_HOST = "gea.esac.esa.int"
TAP_SYNC_PATHS = {"gaia": "/tap-server/tap/sync", "irsa": "/TAP/sync"}

# Table per service and release; a service without the release is not asked.
TAP_TABLES = {
    "gaia": {
        GaiaRelease.DR3: "gaiadr3.gaia_source",
        GaiaRelease.DR4: "gaiadr4.gaia_source",
    },
    "irsa": {GaiaRelease.DR3: "gaia_dr3_source"},
}
VIZIER_TABLES = {GaiaRelease.DR3: "I/355/gaiadr3"}

COLUMNS = (
    "source_id",
    "ra",
    "dec",
    "ref_epoch",
    "pmra",
    "pmdec",
    "parallax",
    "phot_g_mean_mag",
)
# VizieR's names for COLUMNS (no ref_epoch: VIZIER_EPOCH), with their units.
VIZIER_COLUMNS = ("Source", "RA_ICRS", "DE_ICRS", "pmRA", "pmDE", "Plx", "Gmag")
VIZIER_UNITS = ("", "deg", "deg", "mas/yr", "mas/yr", "mas", "mag")
VIZIER_TABLE_MARKER = "#Table\tI_355_gaiadr3:"
VIZIER_EPOCH_MARKER = "#Column\tRA_ICRS\t(F15.11)\tRight ascension (ICRS) at Ep=2016.0"
VIZIER_EPOCH = 2016.0
# More rows than this in one cone is reported as BAD_RESPONSE rather than
# silently truncated. The ESA archive's own hard limit is 50000 rows.
MAX_ROWS = 20000


def gaia_release_id(release: GaiaRelease) -> str:
    """``release_or_snapshot`` of a Gaia release, e.g. ``gaiadr3``."""
    return f"gaia{release.value.lower()}"


def serves(host: str, release: GaiaRelease) -> bool:
    """Whether ``host`` has ``release`` (only the ESA archive has DR4)."""
    service = SERVICE_OF_HOST[host]
    if service == "vizier":
        return release in VIZIER_TABLES
    return release in TAP_TABLES[service]


def cone_adql(table: str, ra_deg: float, dec_deg: float, radius_deg: float) -> str:
    return (
        f"SELECT TOP {MAX_ROWS + 1} {', '.join(COLUMNS)} FROM {table} "
        "WHERE 1 = CONTAINS(POINT('ICRS', ra, dec), "
        f"CIRCLE('ICRS', {ra_deg!r}, {dec_deg!r}, {radius_deg!r})) "
        "ORDER BY source_id"
    )


def cone_request(
    host: str, release: GaiaRelease, ra_deg: float, dec_deg: float, radius_arcsec: float
) -> HttpRequest:
    """The cone query in ``host``'s form; ``serves(host, release)`` must hold."""
    service = SERVICE_OF_HOST[host]
    if service == "vizier":
        return HttpRequest(
            "GET",
            f"https://{host}{VIZIER_ASU_TSV_PATH}",
            (
                ("-source", VIZIER_TABLES[release]),
                ("-c", f"{ra_deg!r} {dec_deg:+}"),
                ("-c.rs", repr(radius_arcsec)),
                ("-out", ",".join(VIZIER_COLUMNS)),
                ("-out.max", str(MAX_ROWS + 1)),
            ),
        )
    query = cone_adql(
        TAP_TABLES[service][release], ra_deg, dec_deg, radius_arcsec / 3600.0
    )
    return HttpRequest(
        "POST",
        f"https://{host}{TAP_SYNC_PATHS[service]}",
        (
            ("REQUEST", "doQuery"),
            ("LANG", "ADQL"),
            ("FORMAT", "csv"),
            ("QUERY", query),
        ),
    )


def gaia_release(base: str, payload: str, host: str | None) -> str:
    """``base`` (e.g. ``gaiadr3``), plus the host for any but the ESA archive.

    A VizieR answer names its server; a TAP answer does not, so its host
    comes from the cache entry.
    """
    if host is None:
        server = SERVER_PATTERN.search(payload)
        host = None if server is None else server.group(1)
    if host is None or host == ESA_HOST or host not in KNOWN_HOSTS["gaia"]:
        return base
    return f"{base} ({host})"


class GaiaAdapter:
    """Cached, polite Gaia cone queries."""

    def __init__(
        self,
        cache: DiskCache,
        client: PoliteClient,
        config: Config,
    ) -> None:
        if client.source is not Source.GAIA:
            raise ValueError("the Gaia adapter needs the Gaia client")
        self._cache = cache
        self._client = client
        self._policy = CachePolicy.for_source(config, Source.GAIA)
        self._coord_decimals = config.cache_coord_decimals
        self._hosts = config.mirrors.gaia

    def cone(
        self,
        context: QueryContext,
        *,
        release: GaiaRelease,
        ra_deg: float,
        dec_deg: float,
        radius_arcsec: float,
    ) -> CatalogResult[GaiaSource] | Unavailable:
        """Raises ``ValueError`` if no host in ``mirrors.gaia`` has ``release``."""
        hosts = [host for host in self._hosts if serves(host, release)]
        if not hosts:
            raise ValueError(
                f"Gaia {release} is served only by {ESA_HOST}, which is not in "
                "mirrors.gaia"
            )
        key = CacheKey.of(
            Source.GAIA,
            gaia_release_id(release),
            {"ra_deg": ra_deg, "dec_deg": dec_deg, "radius_arcsec": radius_arcsec},
            self._coord_decimals,
        )
        requests = tuple(
            cone_request(
                host,
                release,
                key.number("ra_deg"),
                key.number("dec_deg"),
                key.number("radius_arcsec"),
            )
            for host in hosts
        )
        return cached_query(
            self._cache,
            context,
            key,
            self._policy,
            lambda: self._client.fetch_first(requests, parse_gaia),
            parse_gaia,
            lambda payload, host: gaia_release(key.release, payload, host),
        )


def parse_gaia(text: str) -> tuple[GaiaSource, ...]:
    """Sources in a Gaia answer of either form, by source ID."""
    if text.lstrip().startswith("#"):
        return parse_gaia_vizier_tsv(text)
    return parse_gaia_csv(text)


def parse_gaia_csv(text: str) -> tuple[GaiaSource, ...]:
    """Sources in a Gaia TAP CSV response with the ``COLUMNS`` header."""
    rows = list(csv.reader(text.splitlines()))
    if not rows or tuple(rows[0]) != COLUMNS:
        raise ResponseError(f"unexpected header: {rows[0] if rows else 'empty'}")
    body = [row for row in rows[1:] if row]
    if len(body) > MAX_ROWS:
        raise ResponseError(f"more than {MAX_ROWS} sources in the cone")
    return _sorted(
        _source(dict(zip(COLUMNS, _cells(row), strict=True))) for row in body
    )


def parse_gaia_vizier_tsv(text: str) -> tuple[GaiaSource, ...]:
    """Sources in a VizieR ``asu-tsv`` response for ``I/355/gaiadr3``."""
    lines = [line.rstrip("\r") for line in text.split("\n")]
    if VIZIER_TABLE_MARKER not in lines:
        raise ResponseError("not a VizieR I/355/gaiadr3 table")
    if not any(line.startswith(VIZIER_EPOCH_MARKER) for line in lines):
        raise ResponseError("RA_ICRS is not described as at Ep=2016.0")
    data = [line for line in lines if line.strip() and not line.startswith("#")]
    if not data:
        return ()
    if len(data) < 3:
        raise ResponseError("truncated table header")
    header, units, dashes, *rows = data
    if tuple(cell.strip() for cell in header.split("\t")) != VIZIER_COLUMNS:
        raise ResponseError(f"unexpected columns: {header!r}")
    if tuple(cell.strip() for cell in units.split("\t")) != VIZIER_UNITS:
        raise ResponseError(f"unexpected units: {units!r}")
    if set(dashes.replace("\t", "")) != {"-"}:
        raise ResponseError("missing header separator")
    if len(rows) > MAX_ROWS:
        raise ResponseError(f"more than {MAX_ROWS} sources in the cone")
    sources = []
    for row in rows:
        cells = row.split("\t")
        if len(cells) != len(VIZIER_COLUMNS):
            raise ResponseError(
                f"expected {len(VIZIER_COLUMNS)} cells, got {len(cells)}"
            )
        source_id, ra, dec, pmra, pmdec, parallax, g_mag = cells
        sources.append(
            _source(
                {
                    "source_id": source_id,
                    "ra": ra,
                    "dec": dec,
                    "ref_epoch": repr(VIZIER_EPOCH),
                    "pmra": pmra,
                    "pmdec": pmdec,
                    "parallax": parallax,
                    "phot_g_mean_mag": g_mag,
                }
            )
        )
    return _sorted(sources)


def _cells(row: list[str]) -> list[str]:
    if len(row) != len(COLUMNS):
        raise ResponseError(f"expected {len(COLUMNS)} cells, got {len(row)}")
    return row


def _sorted(sources: Iterable[GaiaSource]) -> tuple[GaiaSource, ...]:
    return tuple(sorted(sources, key=lambda source: source.source_id))


def _source(cell: dict[str, str]) -> GaiaSource:
    try:
        return GaiaSource(
            source_id=required_int(cell["source_id"], "source_id"),
            ra_deg=required_float(cell["ra"], "ra"),
            dec_deg=required_float(cell["dec"], "dec"),
            ref_epoch_jyear=required_float(cell["ref_epoch"], "ref_epoch"),
            pmra_mas_yr=optional_float(cell["pmra"], "pmra"),
            pmdec_mas_yr=optional_float(cell["pmdec"], "pmdec"),
            parallax_mas=optional_float(cell["parallax"], "parallax"),
            phot_g_mean_mag=optional_float(cell["phot_g_mean_mag"], "phot_g_mean_mag"),
        )
    except ValueError as exc:  # pydantic's ValidationError is a ValueError
        raise ResponseError(f"invalid Gaia row: {exc}") from exc
