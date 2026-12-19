"""Optional diagnostic plots (``--plots``; TP-24, SPEC 6 Outputs).

May import only ``varstar_preflight.models``. ``matplotlib`` is an optional
extra (``plots``) and is imported inside functions, never at module level.
Plots only draw what ``api`` passes in; they never touch a report, so they
cannot change a severity.
"""

from __future__ import annotations

import importlib.util
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from varstar_preflight.models import LightCurvePoint

PHASE_PLOT_FILE = "phase_folded.png"
# Two cycles, so a minimum or maximum at phase 0 or 1 is seen whole.
CYCLES = 2
INSTALL_HINT = "pip install 'varstar-preflight[plots]'"


def available() -> bool:
    """Whether the optional ``plots`` extra (matplotlib) is installed."""
    return importlib.util.find_spec("matplotlib") is not None


@dataclass(frozen=True)
class PhaseFold:
    """A light curve folded on ``period_days``, in file order.

    Phase zero is the earliest timestamp: the light curve is MJD-UTC while
    ``ephemeris_epoch_hjd_utc`` is HJD-UTC, and varstar-preflight converts
    neither (SPEC 2.2), so the plot does not claim to show the ephemeris.
    """

    period_days: float
    zero_mjd_utc: float
    phases: tuple[float, ...]  # each in [0, 1)
    mags: tuple[float, ...]
    mag_errs: tuple[float | None, ...]


def fold(points: Sequence[LightCurvePoint], period_days: float) -> PhaseFold:
    if not points:
        raise ValueError("an empty light curve cannot be folded")
    if not period_days > 0:
        raise ValueError(f"period_days must be positive, got {period_days}")
    zero = min(point.time_mjd_utc for point in points)
    return PhaseFold(
        period_days=period_days,
        zero_mjd_utc=zero,
        phases=tuple(
            ((point.time_mjd_utc - zero) / period_days) % 1.0 for point in points
        ),
        mags=tuple(point.mag for point in points),
        mag_errs=tuple(point.mag_err for point in points),
    )


def write_phase_plot(folded: PhaseFold, path: Path, *, title: str) -> None:
    """Write ``folded`` as a PNG at ``path``; the same input gives the same bytes.

    Raises ``ModuleNotFoundError`` without the ``plots`` extra and
    ``OSError`` if ``path`` cannot be written.
    """
    try:
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.figure import Figure
    except ModuleNotFoundError as exc:
        raise ModuleNotFoundError(
            f"plots need the optional matplotlib extra: {INSTALL_HINT}"
        ) from exc

    # Figure + Agg canvas, not pyplot: no global state, no display needed.
    figure = Figure(figsize=(8.0, 5.0), dpi=100, layout="constrained")
    FigureCanvasAgg(figure)
    axes = figure.add_subplot()
    with_err = [i for i, err in enumerate(folded.mag_errs) if err is not None]
    without_err = [i for i, err in enumerate(folded.mag_errs) if err is None]
    for cycle in range(CYCLES):
        label = "observations" if cycle == 0 else None
        if with_err:
            axes.errorbar(
                [folded.phases[i] + cycle for i in with_err],
                [folded.mags[i] for i in with_err],
                yerr=[folded.mag_errs[i] for i in with_err],
                fmt=".",
                color="tab:blue",
                ecolor="0.7",
                markersize=4,
                elinewidth=0.8,
                label=label,
            )
        if without_err:
            axes.plot(
                [folded.phases[i] + cycle for i in without_err],
                [folded.mags[i] for i in without_err],
                ".",
                color="tab:blue",
                markersize=4,
                label=None if with_err else label,
            )
    axes.set_xlim(0.0, float(CYCLES))
    axes.invert_yaxis()  # brighter (smaller magnitude) up
    axes.set_xlabel(
        f"Phase (P = {folded.period_days:g} d; phase 0 at MJD "
        f"{folded.zero_mjd_utc:.5f} UTC, the earliest point, not the ephemeris epoch)",
        fontsize=8,
    )
    axes.set_ylabel("Magnitude (as given in the light curve)")
    axes.set_title(f"{title}\n{len(folded.mags)} points, shown twice", fontsize=10)
    axes.grid(True, linewidth=0.3, alpha=0.5)
    # No software or date stamp, so reruns give identical bytes.
    figure.savefig(path, format="png", metadata={"Software": None})
