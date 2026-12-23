"""Terminal summary (TP-20)."""

from __future__ import annotations

from tests.fakes import report
from varstar_preflight.models import DISCLAIMER, AuditInput, CheckId
from varstar_preflight.report import WIDTH, format_summary


def flat(text: str) -> str:
    return " ".join(text.split())


def test_summary_lists_every_check_in_order() -> None:
    text = format_summary(report())
    positions = [text.index(f"{check}:") for check in CheckId]
    assert positions == sorted(positions)
    assert text.startswith("varstar-preflight 0.1.0.dev0: overall WARN\n")
    assert "Gaia DR3 target: RESOLVED (source_id 42)" in text
    assert "experimental" not in text


def test_summary_flags_an_experimental_gaia_release() -> None:
    dr4 = AuditInput.from_user(ra=123.456, dec=-45.678, gaia_release="DR4")
    summary = report().input_summary.model_copy(update={"input": dr4})
    text = format_summary(report(input_summary=summary))
    assert "Gaia DR4 target: RESOLVED (source_id 42)" in text
    assert "Gaia DR4 is experimental" in flat(text)
    assert "https://www.cosmos.esa.int/web/gaia/dr4-known-issues" in text


def test_summary_shows_reason_codes_and_citations() -> None:
    text = format_summary(report())
    assert "[INPUT_MISSING] no period given" in text
    assert "Data acknowledgments:" in text
    assert "gaia: thanks gaia" in text


def test_summary_ends_with_disclaimer_and_is_deterministic() -> None:
    text = format_summary(report())
    assert flat(text).endswith(flat(DISCLAIMER))
    assert text.endswith("\n")
    assert format_summary(report()) == text


def test_summary_lines_fit_the_width() -> None:
    assert all(len(line) <= WIDTH for line in format_summary(report()).splitlines())
