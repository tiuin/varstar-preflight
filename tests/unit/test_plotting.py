"""Phase-folded light-curve plot (TP-24, SPEC 6 Outputs).

Synthetic light curves only. Pixels are not compared (they depend on the
matplotlib version); the tests check folding exactly, and that a PNG is
written, reproducibly, without touching the report.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.unit.test_api import NOW, by_id
from varstar_preflight import cli
from varstar_preflight.api import audit, plots_available, write_plots
from varstar_preflight.models import CheckId, LightCurvePoint
from varstar_preflight.plotting import PHASE_PLOT_FILE, fold, write_phase_plot

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
PERIOD = 0.5


def point(t: float, mag: float = 12.0, err: float | None = 0.02) -> LightCurvePoint:
    return LightCurvePoint(t, mag, err)


def write_csv(tmp_path: Path, rows: int = 40) -> Path:
    path = tmp_path / "lc.csv"
    lines = [
        f"{61000.0 + n * 0.13:.5f},{12.0 + (n % 7) / 10:.2f},0.02" for n in range(rows)
    ]
    path.write_text("time_mjd_utc,mag,mag_err\n" + "\n".join(lines) + "\n", "utf-8")
    return path


# --- Folding -----------------------------------------------------------------


def test_phase_zero_is_the_earliest_point_whatever_the_file_order() -> None:
    folded = fold([point(61001.25), point(61000.0), point(61000.75)], PERIOD)
    assert folded.zero_mjd_utc == 61000.0
    assert folded.phases == (0.5, 0.0, 0.5)


def test_phases_stay_in_one_cycle() -> None:
    folded = fold([point(61000.0 + n * 0.37) for n in range(50)], 0.29)
    assert all(0.0 <= phase < 1.0 for phase in folded.phases)


def test_values_keep_file_order_and_missing_errors() -> None:
    folded = fold([point(61000.2, 12.5, None), point(61000.1, 12.1)], PERIOD)
    assert folded.mags == (12.5, 12.1)
    assert folded.mag_errs == (None, 0.02)


@pytest.mark.parametrize("period", [0.0, -1.0, float("nan")])
def test_a_non_positive_period_is_refused(period: float) -> None:
    with pytest.raises(ValueError, match="positive"):
        fold([point(61000.0)], period)


def test_an_empty_light_curve_is_refused() -> None:
    with pytest.raises(ValueError, match="empty"):
        fold([], PERIOD)


# --- Rendering ---------------------------------------------------------------


@pytest.mark.parametrize("err", [0.02, None])
def test_png_is_written_and_reproducible(tmp_path: Path, err: float | None) -> None:
    folded = fold([point(61000.0 + n * 0.11, 12 + n % 3, err) for n in range(30)], 0.4)
    first, second = tmp_path / "a.png", tmp_path / "b.png"
    write_phase_plot(folded, first, title="TEST J000000.00+000000.0")
    write_phase_plot(folded, second, title="TEST J000000.00+000000.0")
    data = first.read_bytes()
    assert data.startswith(PNG_SIGNATURE)
    assert data == second.read_bytes()
    assert b"matplotlib" not in data  # no software stamp


# --- Through the API and CLI -------------------------------------------------


def test_write_plots_draws_the_phase_plot(tmp_path: Path) -> None:
    report = audit(
        10.0, 20.0, lightcurve_csv=write_csv(tmp_path), period_days=PERIOD, now=NOW
    )
    before = report.to_json()
    written = write_plots(report, tmp_path / "new" / "plots")
    assert written == (tmp_path / "new" / "plots" / PHASE_PLOT_FILE,)
    assert written[0].read_bytes().startswith(PNG_SIGNATURE)
    assert report.to_json() == before  # plots never change the report


@pytest.mark.parametrize(
    ("with_csv", "with_period"), [(False, True), (True, False), (False, False)]
)
def test_no_phase_plot_without_csv_and_period(
    tmp_path: Path, with_csv: bool, with_period: bool
) -> None:
    report = audit(
        10.0,
        20.0,
        lightcurve_csv=write_csv(tmp_path) if with_csv else None,
        period_days=PERIOD if with_period else None,
        now=NOW,
    )
    assert write_plots(report, tmp_path / "plots") == ()
    assert not (tmp_path / "plots").exists()


def test_no_phase_plot_for_a_header_only_csv(tmp_path: Path) -> None:
    report = audit(
        10.0, 20.0, lightcurve_csv=write_csv(tmp_path, 0), period_days=PERIOD, now=NOW
    )
    assert by_id(report)[CheckId.COMPLETENESS].metrics["lightcurve_rows"] == 0
    assert write_plots(report, tmp_path / "plots") == ()


def test_an_unwritable_directory_is_a_value_error(tmp_path: Path) -> None:
    report = audit(
        10.0, 20.0, lightcurve_csv=write_csv(tmp_path), period_days=PERIOD, now=NOW
    )
    blocker = tmp_path / "a file"
    blocker.write_text("not a directory", encoding="utf-8")
    with pytest.raises(ValueError, match="cannot write"):
        write_plots(report, blocker)


def test_plots_are_available_in_the_dev_environment() -> None:
    assert plots_available()


def test_cli_writes_plots_and_says_so(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = ["--ra", "10", "--dec", "20", "--plots", str(tmp_path / "plots")]
    csv = ["--lightcurve-csv", str(write_csv(tmp_path)), "--period-days", "0.5"]
    assert cli.main(argv + csv) == 0
    expected = f"Plots: wrote {tmp_path / 'plots' / PHASE_PLOT_FILE}"
    assert expected in capsys.readouterr().out
    assert cli.main(argv) == 0
    assert "Plots: none written" in capsys.readouterr().out


def test_cli_without_the_plots_extra_exits_2_before_auditing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "plots_available", lambda: False)
    monkeypatch.setattr(cli, "audit", lambda *a, **k: pytest.fail("audited"))
    assert cli.main(["--ra", "10", "--dec", "20", "--plots", "out"]) == 2
    assert "varstar-preflight[plots]" in capsys.readouterr().err
