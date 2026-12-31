"""SSO_SKYBOT: was a known solar-system object there at the peak? (SPEC 3.2 #4, TP-17).

One SkyBoT cone at the raw input position and ``peak_epoch_mjd_utc``. It is
wide, because SkyBoT can misplace a comet by arcminutes (TP-68); any other
object counts only within the narrower ``sso_radius_arcsec``. An object there
is a ``WARN`` unless it is too faint to matter in the declared survey's data;
none is a ``PASS`` that means "no known object", not "no object".
Separations are recomputed here from the returned positions, so they do not
depend on the service's rounding.
"""

from __future__ import annotations

import math
from collections.abc import Mapping

from varstar_preflight.checks.astrometry import separation_arcsec
from varstar_preflight.config import Config
from varstar_preflight.models import (
    CatalogResult,
    CheckId,
    Finding,
    ParameterValue,
    Provenance,
    Severity,
    SsoObject,
    Survey,
    stale_capped,
)

THRESHOLD_KEYS = (
    "sso_radius_arcsec",
    "sso_comet_radius_arcsec",
    "timeout_s.skybot",
)
COMET_CHECK = "for a sudden brightening also use JPL's Small-Body Identification Tool"


def faint_limit_keys(survey: Survey) -> tuple[str, ...]:
    """Config keys behind ``faint_limit_mag``."""
    return ("flux_ratio_warn", f"survey_faint_mag.{survey.value}")


def faint_limit_mag(survey: Survey, config: Config) -> float:
    """Magnitude beyond which an object cannot matter in ``survey``'s data.

    There it has less than ``flux_ratio_warn`` of the flux of the faintest star
    the survey is useful for. Never brighter than that star. SkyBoT predicts V;
    the difference from the survey's own band is ignored.
    """
    margin = -2.5 * math.log10(min(config.flux_ratio_warn, 1.0))
    return config.survey_faint_mag.get(survey.value) + margin


def check_sso_skybot(
    *,
    ra_deg: float,
    dec_deg: float,
    epoch_mjd_utc: float,
    radius_arcsec: float,
    comet_radius_arcsec: float,
    skybot: CatalogResult[SsoObject],
    faint_limit: float | None,
    thresholds: Mapping[str, ParameterValue],
) -> Finding:
    """``faint_limit``: objects predicted fainter than this magnitude do not count.

    ``None`` when no survey was declared: then every object counts. So does an
    object without a predicted magnitude, and every comet: an outburst can make
    one far brighter than predicted. Comets count out to
    ``comet_radius_arcsec``, everything else to ``radius_arcsec``.
    """
    measured = (
        (separation_arcsec(ra_deg, dec_deg, obj.ra_deg, obj.dec_deg), obj)
        for obj in skybot.rows
    )
    objects = sorted(
        (
            (sep, obj)
            for sep, obj in measured
            if sep <= (comet_radius_arcsec if obj.is_comet else radius_arcsec)
        ),
        key=lambda item: (item[0], item[1].name),
    )
    provenance = Provenance(thresholds=thresholds, sources=(skybot.record,))
    epoch = f"at MJD {epoch_mjd_utc} (UTC)"
    where = f'within {radius_arcsec}" (comets: {comet_radius_arcsec}") {epoch}'
    faint = [item for item in objects if _too_faint(item[1], faint_limit)]
    counted = [item for item in objects if not _too_faint(item[1], faint_limit)]
    comets_missed = f"SkyBoT can misplace a comet by even more: {COMET_CHECK}"
    if counted:
        severity = Severity.WARN
        reason = (
            f"{len(counted)} known solar-system object(s) {where}: "
            f"{_listed(counted)}; "
            "a moving object crossing the aperture can mimic an outburst or "
            "eclipse at that epoch"
        )
        if any(sep > radius_arcsec for sep, _ in counted):
            reason += (
                "; SkyBoT's comet positions can be arcminutes off, so a comet "
                f"listed far away may have been at your position: {COMET_CHECK}"
            )
        summary = "known solar-system object nearby"
    elif faint:
        severity = Severity.PASS
        reason = (
            f"no known solar-system object {where} bright enough to matter; "
            f"unknown objects are not excluded, and {comets_missed}"
        )
        summary = "no known solar-system object bright enough to matter"
    else:
        severity = Severity.PASS
        reason = (
            f"no known solar-system object {where}; unknown or faint objects "
            f"are not excluded, and {comets_missed}"
        )
        summary = "no known solar-system object"
    if faint:
        reason += (
            f"; {len(faint)} too faint to affect the survey's data (predicted "
            f"fainter than V {faint_limit:.1f}): {_listed(faint)}"
        )
    capped = stale_capped(severity, provenance)
    if capped is not severity:
        reason += "; SkyBoT data came from an expired cache entry"
    return Finding(
        check_id=CheckId.SSO_SKYBOT,
        severity=capped,
        summary=summary,
        reason=reason,
        metrics={
            "objects": tuple(
                {"name": obj.name, "sep_arcsec": s, "vmag": obj.vmag}
                for s, obj in objects
            ),
        },
        provenance=provenance,
    )


def _too_faint(obj: SsoObject, faint_limit: float | None) -> bool:
    if faint_limit is None or obj.vmag is None or obj.is_comet:
        return False
    return obj.vmag > faint_limit


def _listed(objects: list[tuple[float, SsoObject]]) -> str:
    listed = ", ".join(f'{obj.name} ({sep:.1f}")' for sep, obj in objects[:5])
    return listed + (f" and {len(objects) - 5} more" if len(objects) > 5 else "")
