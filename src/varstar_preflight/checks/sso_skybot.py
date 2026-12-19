"""SSO_SKYBOT: was a known solar-system object there at the peak? (SPEC 3.2 #4, TP-17).

One SkyBoT cone at the raw input position and ``peak_epoch_mjd_utc``. Any
object returned is a ``WARN``; an empty answer is a ``PASS`` that means "no
known object", not "no object". Separations are recomputed here from the
returned positions, so they do not depend on the service's rounding.
"""

from __future__ import annotations

from collections.abc import Mapping

from varstar_preflight.checks.astrometry import separation_arcsec
from varstar_preflight.models import (
    CatalogResult,
    CheckId,
    Finding,
    ParameterValue,
    Provenance,
    Severity,
    SsoObject,
    stale_capped,
)

THRESHOLD_KEYS = ("sso_radius_arcsec", "timeout_s.skybot")


def check_sso_skybot(
    *,
    ra_deg: float,
    dec_deg: float,
    epoch_mjd_utc: float,
    radius_arcsec: float,
    skybot: CatalogResult[SsoObject],
    thresholds: Mapping[str, ParameterValue],
) -> Finding:
    objects = sorted(
        (
            (separation_arcsec(ra_deg, dec_deg, obj.ra_deg, obj.dec_deg), obj)
            for obj in skybot.rows
        ),
        key=lambda item: (item[0], item[1].name),
    )
    provenance = Provenance(thresholds=thresholds, sources=(skybot.record,))
    where = f'within {radius_arcsec}" at MJD {epoch_mjd_utc} (UTC)'
    if objects:
        severity = Severity.WARN
        sep, nearest = objects[0]
        listed = ", ".join(f'{obj.name} ({s:.1f}")' for s, obj in objects[:5])
        more = f" and {len(objects) - 5} more" if len(objects) > 5 else ""
        reason = (
            f"{len(objects)} known solar-system object(s) {where}: {listed}{more}; "
            "a moving object crossing the aperture can mimic an outburst or "
            "eclipse at that epoch"
        )
        summary = "known solar-system object nearby"
    else:
        severity = Severity.PASS
        reason = (
            f"no known solar-system object {where}; unknown or faint objects "
            "are not excluded"
        )
        summary = "no known solar-system object"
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
