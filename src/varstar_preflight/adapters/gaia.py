"""Gaia cone search through the ESA Gaia Archive TAP service (TP-09, SPEC 5).

Synchronous ADQL query, CSV output. The table and column names were checked
against the live DR3 service on 2026-12-19: ``ra``/``dec`` in degrees at
``ref_epoch`` (Julian year, TCB), ``pmra`` (mu_alpha* = mu_alpha cos dec)
and ``pmdec`` in mas/yr, ``parallax`` in mas; proper motion and parallax are
empty for 2-parameter solutions. See the DR3 data model:
https://gea.esac.esa.int/archive/documentation/GDR3/Gaia_archive/chap_datamodel/sec_dm_main_source_catalogue/ssec_dm_gaia_source.html

Only releases in ``ENABLED_GAIA_RELEASES`` can be queried; DR4 is enabled
once its tables are verified and a DR4 fixture passes (BACKLOG TP-09).
"""

from __future__ import annotations

import csv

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
from varstar_preflight.config import Config
from varstar_preflight.models import (
    ENABLED_GAIA_RELEASES,
    CatalogResult,
    GaiaRelease,
    GaiaSource,
    QueryContext,
    Source,
    Unavailable,
)

GAIA_TAP_SYNC_PATH = "/tap-server/tap/sync"


def endpoint(host: str) -> str:
    """The service URL on ``host``, one of ``config.mirrors`` (TP-56)."""
    return f"https://{host}{GAIA_TAP_SYNC_PATH}"


TABLES = {GaiaRelease.DR3: "gaiadr3.gaia_source"}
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
# More rows than this in one cone is reported as BAD_RESPONSE rather than
# silently truncated. The archive's own hard limit is 50000 rows.
MAX_ROWS = 20000


def gaia_release_id(release: GaiaRelease) -> str:
    """``release_or_snapshot`` of a Gaia release, e.g. ``gaiadr3``."""
    return f"gaia{release.value.lower()}"


def cone_adql(table: str, ra_deg: float, dec_deg: float, radius_deg: float) -> str:
    return (
        f"SELECT TOP {MAX_ROWS + 1} {', '.join(COLUMNS)} FROM {table} "
        "WHERE 1 = CONTAINS(POINT('ICRS', ra, dec), "
        f"CIRCLE('ICRS', {ra_deg!r}, {dec_deg!r}, {radius_deg!r})) "
        "ORDER BY source_id"
    )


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
        self._urls = tuple(endpoint(host) for host in config.mirrors.gaia)

    def cone(
        self,
        context: QueryContext,
        *,
        release: GaiaRelease,
        ra_deg: float,
        dec_deg: float,
        radius_arcsec: float,
    ) -> CatalogResult[GaiaSource] | Unavailable:
        """Raises ``ValueError`` for a release that is not enabled."""
        if release not in ENABLED_GAIA_RELEASES:
            raise ValueError(f"Gaia {release} is not enabled yet (TP-09)")
        key = CacheKey.of(
            Source.GAIA,
            gaia_release_id(release),
            {"ra_deg": ra_deg, "dec_deg": dec_deg, "radius_arcsec": radius_arcsec},
            self._coord_decimals,
        )
        params = key.parameters
        query = cone_adql(
            TABLES[release],
            _number(params["ra_deg"]),
            _number(params["dec_deg"]),
            _number(params["radius_arcsec"]) / 3600.0,
        )
        requests = tuple(
            HttpRequest(
                "POST",
                url,
                (
                    ("REQUEST", "doQuery"),
                    ("LANG", "ADQL"),
                    ("FORMAT", "csv"),
                    ("QUERY", query),
                ),
            )
            for url in self._urls
        )
        return cached_query(
            self._cache,
            context,
            key,
            self._policy,
            lambda: self._client.fetch_first(requests, parse_gaia_csv),
            parse_gaia_csv,
        )


def _number(value: object) -> float:
    if not isinstance(value, float):
        raise TypeError(f"expected a float query parameter, got {value!r}")
    return value


def parse_gaia_csv(text: str) -> tuple[GaiaSource, ...]:
    """Sources in a Gaia TAP CSV response with the ``COLUMNS`` header."""
    rows = list(csv.reader(text.splitlines()))
    if not rows or tuple(rows[0]) != COLUMNS:
        raise ResponseError(f"unexpected header: {rows[0] if rows else 'empty'}")
    body = [row for row in rows[1:] if row]
    if len(body) > MAX_ROWS:
        raise ResponseError(f"more than {MAX_ROWS} sources in the cone")
    return tuple(_source(row) for row in body)


def _source(row: list[str]) -> GaiaSource:
    if len(row) != len(COLUMNS):
        raise ResponseError(f"expected {len(COLUMNS)} cells, got {len(row)}")
    cell = dict(zip(COLUMNS, row, strict=True))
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
