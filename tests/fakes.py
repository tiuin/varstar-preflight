"""Shared test fakes (BACKLOG TP-59).

``EmptyOfflineCache``: ``DataServices`` with nothing cached and no network.
Every catalog query returns ``Unavailable(OFFLINE_MISS)``, as the real cache
does offline for a position it has never fetched; tests subclass it to serve
the one source they need. Light-curve files are read as in ``services``.
"""

from __future__ import annotations

from pathlib import Path

from varstar_preflight.adapters.gaia import gaia_release_id
from varstar_preflight.adapters.lightcurve import read_lightcurve_csv
from varstar_preflight.adapters.skybot import SKYBOT_SERVICE
from varstar_preflight.adapters.vsx import VSX_CATALOG
from varstar_preflight.config import Config
from varstar_preflight.models import (
    CacheStatus,
    CatalogResult,
    GaiaRelease,
    GaiaSource,
    ParameterValue,
    QueryContext,
    ReasonCode,
    Source,
    SourceRecord,
    SsoObject,
    Unavailable,
    VsxEntry,
)
from varstar_preflight.provenance import canonical_parameters


class EmptyOfflineCache:
    """``DataServices`` with nothing cached and no network."""

    def __init__(self, config: Config) -> None:
        self._coord_decimals = config.cache_coord_decimals

    def _miss(
        self,
        context: QueryContext,
        source: Source,
        release: str,
        parameters: dict[str, ParameterValue],
    ) -> Unavailable:
        assert context.offline, "EmptyOfflineCache serves offline audits only"
        return Unavailable(
            reason_code=ReasonCode.OFFLINE_MISS,
            reason=f"offline, and this {source.value} query is not in the cache",
            record=SourceRecord(
                source=source,
                release_or_snapshot=release,
                query_timestamp_utc=None,
                cache_status=CacheStatus.MISS,
                attempts=0,
                parameters=canonical_parameters(parameters, self._coord_decimals),
            ),
        )

    def gaia_cone(
        self,
        context: QueryContext,
        *,
        release: GaiaRelease,
        ra_deg: float,
        dec_deg: float,
        radius_arcsec: float,
    ) -> CatalogResult[GaiaSource] | Unavailable:
        return self._miss(
            context,
            Source.GAIA,
            gaia_release_id(release),
            {"ra_deg": ra_deg, "dec_deg": dec_deg, "radius_arcsec": radius_arcsec},
        )

    def vsx_cone(
        self,
        context: QueryContext,
        *,
        ra_deg: float,
        dec_deg: float,
        radius_arcsec: float,
    ) -> CatalogResult[VsxEntry] | Unavailable:
        return self._miss(
            context,
            Source.VSX,
            VSX_CATALOG,
            {"ra_deg": ra_deg, "dec_deg": dec_deg, "radius_arcsec": radius_arcsec},
        )

    def skybot_cone(
        self,
        context: QueryContext,
        *,
        ra_deg: float,
        dec_deg: float,
        radius_arcsec: float,
        epoch_mjd_utc: float,
    ) -> CatalogResult[SsoObject] | Unavailable:
        return self._miss(
            context,
            Source.SKYBOT,
            SKYBOT_SERVICE,
            {
                "ra_deg": ra_deg,
                "dec_deg": dec_deg,
                "radius_arcsec": radius_arcsec,
                "epoch_mjd_utc": epoch_mjd_utc,
            },
        )

    def lightcurve_rows(self, path: Path) -> int:
        return len(read_lightcurve_csv(path))
