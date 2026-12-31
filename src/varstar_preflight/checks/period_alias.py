"""PERIOD_ALIAS: is the period a trap value or an alias of the catalog period?

SPEC 3.2 #3. A period cannot be an alias of itself, so each test needs a
reference: (a) the sampling windows themselves (trap values), (b) the VSX
period of the matched catalog entry. Both use one frequency-space helper.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from varstar_preflight.config import Config
from varstar_preflight.models import (
    AuditInput,
    CheckId,
    Finding,
    Provenance,
    ReasonCode,
    Severity,
    Source,
    stale_capped,
    worst,
)

# Metric the VSX_CROSSMATCH finding uses for the matched entry's period (SPEC 3.2).
VSX_PERIOD_METRIC = "vsx_period_days"

# P / P_vsx when P was typed in hours or minutes instead of days (TP-75).
WRONG_UNIT_RATIOS = {"HOURS": 24.0, "MINUTES": 1440.0}

THRESHOLD_KEYS = (
    "alias_agreement_factor",
    "alias_multiples",
    "alias_orders_k",
    "alias_rel_tol",
    "alias_window_periods_days",
)


@dataclass(frozen=True)
class WindowAlias:
    """Period seen when a true period is sampled with a window ``T``.

    Frequencies add: ``1/alias = |1/period + k/T|`` with ``k`` signed. A
    negative sum is seen as its absolute value: the light curve is the same,
    only run backwards in phase.
    """

    window_period_days: float
    k: int
    period_days: float


def window_aliases(
    period_days: float, windows_days: Sequence[float], orders: Sequence[int]
) -> tuple[WindowAlias, ...]:
    """All window aliases of ``period_days``, in window order then signed k.

    An alias frequency of zero has no period and is omitted (never infinite).
    """
    if period_days <= 0:
        raise ValueError("period_days must be positive")
    frequency = 1.0 / period_days
    aliases = []
    for window in windows_days:
        for k in sorted({s * order for order in orders for s in (-1, 1)}):
            alias_frequency = abs(frequency + k / window)
            if alias_frequency > 0:
                aliases.append(WindowAlias(window, k, 1.0 / alias_frequency))
    return tuple(aliases)


def _rel_diff(value: float, target: float) -> float:
    return abs(value / target - 1.0)


def _close(value: float, target: float, rel_tol: float) -> bool:
    return _rel_diff(value, target) <= rel_tol


def _is_window_alias(period: float, vsx_period: float, config: Config) -> bool:
    """Whether ``period`` is near a window alias of ``vsx_period``.

    Not when it agrees with ``vsx_period`` itself ``alias_agreement_factor``
    times better than with the nearest alias: then it is that period.
    """
    aliases = window_aliases(
        vsx_period, config.alias_window_periods_days, config.alias_orders_k
    )
    nearest = min((_rel_diff(period, a.period_days) for a in aliases), default=None)
    if nearest is None or nearest > config.alias_rel_tol:
        return False
    return _rel_diff(period, vsx_period) * config.alias_agreement_factor > nearest


def check_period_alias(
    audit_input: AuditInput, config: Config, vsx_finding: Finding
) -> Finding:
    if vsx_finding.check_id is not CheckId.VSX_CROSSMATCH:
        raise ValueError("vsx_finding must be the VSX_CROSSMATCH finding")
    thresholds = config.values_for(THRESHOLD_KEYS)
    period = audit_input.period_days
    if period is None:
        return Finding.not_checked(
            CheckId.PERIOD_ALIAS,
            ReasonCode.INPUT_MISSING,
            summary="no period given",
            reason="period_days was not given, so aliases could not be checked",
            thresholds=thresholds,
        )

    tol = config.alias_rel_tol
    windows = config.alias_window_periods_days
    reasons: list[str] = []

    # (a) Trap values: P near m*T for a sampling window T.
    trap_hits = tuple(
        {"window_period_days": window, "multiple": multiple}
        for window in windows
        for multiple in config.alias_multiples
        if _close(period, multiple * window, tol)
    )
    trap_severity = Severity.WARN if trap_hits else Severity.PASS
    for hit in trap_hits:
        reasons.append(
            f"P is within {tol:.2%} of {hit['multiple']} x "
            f"{hit['window_period_days']} d, a sampling-window trap value"
        )

    # (b) Relation to the catalog period of the matched VSX entry.
    vsx_period = vsx_finding.metrics.get(VSX_PERIOD_METRIC)
    if vsx_period is not None and not isinstance(vsx_period, float):
        raise ValueError(f"{VSX_PERIOD_METRIC} must be a float or None")
    relation: str | None = None
    catalog_reason_code: ReasonCode | None = None
    if vsx_finding.severity is Severity.NOT_CHECKED:
        catalog_severity = Severity.NOT_CHECKED
        catalog_reason_code = vsx_finding.reason_code
        catalog_test = "NOT_CHECKED"
        reasons.append(
            "the VSX catalog could not be checked, so aliases of a catalog "
            "period were not checked (no catalog period is not the same as "
            "an unavailable catalog)"
        )
    elif vsx_period is None:
        catalog_severity = Severity.PASS
        catalog_test = "NO_CATALOG_PERIOD"
        reasons.append(
            "no matched VSX entry with a period, so aliases of a catalog "
            "period could not be checked"
        )
    else:
        catalog_test = "RUN"
        ratio = period / vsx_period
        if _close(ratio, 0.5, tol):
            relation = "HALF"
        elif _close(ratio, 2.0, tol):
            relation = "DOUBLE"
        elif _is_window_alias(period, vsx_period, config):
            relation = "WINDOW_ALIAS"
        catalog_severity = Severity.MANUAL_REVIEW if relation else Severity.PASS
        unit = next(
            (
                name
                for name, factor in WRONG_UNIT_RATIOS.items()
                if relation is None and _close(ratio, factor, tol)
            ),
            None,
        )
        if relation and _close(ratio, 1.0, tol):
            reasons.append(
                f"P agrees with the VSX period {vsx_period} d within {tol:.2%}, "
                "but a sampling alias of that period is also within it, and the "
                "agreement is not close enough to tell the two apart: give more "
                "digits of P if you have them, or judge from the light curve"
            )
        elif relation:
            reasons.append(
                f"P relates to the VSX period {vsx_period} d as {relation}; "
                "one of them may be an alias of the other"
            )
        elif unit is not None:
            relation, catalog_severity = unit, Severity.WARN
            reasons.append(
                f"P = {period} d is {WRONG_UNIT_RATIOS[unit]:.0f} times the VSX "
                f"period {vsx_period} d: was it given in {unit.lower()}? "
                "period_days is in days"
            )
        elif _close(ratio, 1.0, tol):
            reasons.append(f"P agrees with the VSX period {vsx_period} d")
        else:
            reasons.append(
                f"P = {period} d differs from the VSX period {vsx_period} d and is "
                "not half, double or a sampling alias of it: if that entry is your "
                "star, check which period is right"
            )

    vsx_sources = tuple(
        record
        for record in vsx_finding.provenance.sources
        if record.source is Source.VSX
    )
    provenance = Provenance(thresholds=thresholds, sources=vsx_sources)
    uncapped = worst((trap_severity, catalog_severity))
    severity = stale_capped(uncapped, provenance)
    if severity is not uncapped:
        reasons.append("VSX data came from an expired cache entry")

    return Finding(
        check_id=CheckId.PERIOD_ALIAS,
        severity=severity,
        summary={
            Severity.PASS: "no alias relation found",
            Severity.WARN: (
                "period may be in the wrong unit"
                if relation in WRONG_UNIT_RATIOS
                else "period may be an alias"
            ),
            Severity.MANUAL_REVIEW: "period may be an alias of the catalog period",
            Severity.NOT_CHECKED: "catalog period unavailable",
        }[severity],
        reason="; ".join(reasons) if reasons else None,
        reason_code=catalog_reason_code if severity is Severity.NOT_CHECKED else None,
        metrics={
            "period_days": period,
            "trap_hits": trap_hits,
            "alias_candidates": tuple(
                {
                    "window_period_days": alias.window_period_days,
                    "k": alias.k,
                    "period_days": alias.period_days,
                }
                for alias in window_aliases(period, windows, config.alias_orders_k)
            ),
            "catalog_test": catalog_test,
            "vsx_period_days": vsx_period,
            "vsx_relation": relation,
        },
        provenance=provenance,
    )
