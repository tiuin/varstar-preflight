"""``DataServices`` over the real adapters (SPEC 5).

Gaia, VSX and SkyBoT go through their cached, polite adapters. Light-curve
files (TP-43) are not read yet and raise ``NotImplementedError`` as in
``empty_cache``.

``CatalogServices.build`` wires one ``PoliteClient`` per source over a given
cache, transport, clocks and service-limit directory; production and the
golden fixtures differ only in those arguments. ``guard_dir`` is where the
TP-52 limits shared across processes live (the cache directory in
production); ``None`` only where no real service can be reached.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from varstar_preflight.adapters.cache import DiskCache
from varstar_preflight.adapters.empty_cache import EmptyOfflineCache
from varstar_preflight.adapters.gaia import GaiaAdapter
from varstar_preflight.adapters.http_client import (
    PoliteClient,
    RetrySettings,
    Transport,
)
from varstar_preflight.adapters.service_guard import GuardLimits, ServiceGuard
from varstar_preflight.adapters.skybot import SkybotAdapter
from varstar_preflight.adapters.vsx import VsxAdapter
from varstar_preflight.config import Config
from varstar_preflight.models import (
    CatalogResult,
    GaiaRelease,
    GaiaSource,
    QueryContext,
    Source,
    SsoObject,
    Unavailable,
    VsxEntry,
)


class CatalogServices:
    def __init__(
        self,
        gaia: GaiaAdapter,
        vsx: VsxAdapter,
        skybot: SkybotAdapter,
        config: Config,
    ) -> None:
        self._gaia = gaia
        self._vsx = vsx
        self._skybot = skybot
        self._not_yet = EmptyOfflineCache(config)

    @classmethod
    def build(
        cls,
        config: Config,
        cache: DiskCache,
        transport: Transport,
        *,
        clock: Callable[[], float],
        sleep: Callable[[float], None],
        now: Callable[[], datetime],
        guard_dir: Path | None,
        version: str | None = None,
    ) -> CatalogServices:
        def client(source: Source) -> PoliteClient:
            guard = (
                None
                if guard_dir is None
                else ServiceGuard(
                    guard_dir,
                    source,
                    GuardLimits.for_source(config, source),
                    now=now,
                    sleep=sleep,
                )
            )
            return PoliteClient(
                source,
                RetrySettings.for_source(config, source),
                transport,
                clock=clock,
                sleep=sleep,
                guard=guard,
                version=version,
            )

        return cls(
            GaiaAdapter(cache, client(Source.GAIA), config),
            VsxAdapter(cache, client(Source.VSX), config),
            SkybotAdapter(cache, client(Source.SKYBOT), config),
            config,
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
        return self._gaia.cone(
            context,
            release=release,
            ra_deg=ra_deg,
            dec_deg=dec_deg,
            radius_arcsec=radius_arcsec,
        )

    def vsx_cone(
        self,
        context: QueryContext,
        *,
        ra_deg: float,
        dec_deg: float,
        radius_arcsec: float,
    ) -> CatalogResult[VsxEntry] | Unavailable:
        return self._vsx.cone(
            context, ra_deg=ra_deg, dec_deg=dec_deg, radius_arcsec=radius_arcsec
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
        return self._skybot.cone(
            context,
            ra_deg=ra_deg,
            dec_deg=dec_deg,
            radius_arcsec=radius_arcsec,
            epoch_mjd_utc=epoch_mjd_utc,
        )

    def lightcurve_rows(self, path: Path) -> int:
        return self._not_yet.lightcurve_rows(path)
