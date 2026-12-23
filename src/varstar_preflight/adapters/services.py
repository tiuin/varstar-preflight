"""``DataServices`` over the real adapters (SPEC 5).

Gaia, VSX, the known-variable catalogs and SkyBoT go through their cached,
polite adapters; the user's light-curve file through ``adapters.lightcurve``
(TP-43).

``CatalogServices.for_user`` is the production setup (TP-53): the user's disk
cache, the stdlib HTTP transport, the system clocks, and the service limits
kept in the cache directory. Building it contacts nothing; only an online
audit sends requests.

``CatalogServices.build`` wires one ``PoliteClient`` per source over a given
cache, transport, clocks and service-limit directory; production and the
golden fixtures differ only in those arguments. ``guard_dir`` is where the
TP-52 limits shared across processes live (the cache directory in
production); ``None`` only where no real service can be reached.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import datetime
from pathlib import Path

from varstar_preflight.adapters.cache import DiskCache
from varstar_preflight.adapters.cache_dir import default_cache_dir
from varstar_preflight.adapters.gaia import GaiaAdapter
from varstar_preflight.adapters.http_client import (
    PoliteClient,
    RetrySettings,
    Transport,
    UrllibTransport,
    services_of,
    system_monotonic,
    system_sleep,
)
from varstar_preflight.adapters.known_variables import KnownVariablesAdapter
from varstar_preflight.adapters.lightcurve import read_lightcurve_csv
from varstar_preflight.adapters.service_guard import GuardLimits, ServiceGuard
from varstar_preflight.adapters.skybot import SkybotAdapter
from varstar_preflight.adapters.vsx import VsxAdapter
from varstar_preflight.config import Config
from varstar_preflight.models import (
    CatalogResult,
    GaiaRelease,
    GaiaSource,
    KnownVariable,
    QueryContext,
    Source,
    SsoObject,
    Unavailable,
    VsxEntry,
)
from varstar_preflight.provenance import system_now


class CatalogServices:
    def __init__(
        self,
        gaia: GaiaAdapter,
        vsx: VsxAdapter,
        known_variables: KnownVariablesAdapter,
        skybot: SkybotAdapter,
    ) -> None:
        self._gaia = gaia
        self._vsx = vsx
        self._known_variables = known_variables
        self._skybot = skybot

    @classmethod
    def for_user(
        cls, config: Config, environ: Mapping[str, str] | None = None
    ) -> CatalogServices:
        """The real services over the user's cache directory (SPEC 5).

        Raises ``ValueError`` if ``VARSTAR_PREFLIGHT_CACHE_DIR`` is relative.
        """
        root = default_cache_dir(environ)
        return cls.build(
            config,
            DiskCache(root),
            UrllibTransport(),
            clock=system_monotonic,
            sleep=system_sleep,
            now=system_now,
            guard_dir=root,
        )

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
            guards = (
                None
                if guard_dir is None
                else {
                    service: ServiceGuard(
                        guard_dir,
                        service,
                        GuardLimits.for_service(config, service),
                        now=now,
                        sleep=sleep,
                    )
                    for service in services_of(source)
                }
            )
            return PoliteClient(
                source,
                RetrySettings.for_source(config, source),
                transport,
                clock=clock,
                sleep=sleep,
                guards=guards,
                version=version,
            )

        return cls(
            GaiaAdapter(cache, client(Source.GAIA), config),
            VsxAdapter(cache, client(Source.VSX), config),
            KnownVariablesAdapter(cache, client(Source.KNOWN_VARIABLES), config),
            SkybotAdapter(cache, client(Source.SKYBOT), config),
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

    def known_variables_cone(
        self,
        context: QueryContext,
        *,
        ra_deg: float,
        dec_deg: float,
        radius_arcsec: float,
    ) -> CatalogResult[KnownVariable] | Unavailable:
        return self._known_variables.cone(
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
        return len(read_lightcurve_csv(path))
