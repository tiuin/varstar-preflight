"""Terminal summary (TP-20)."""

from __future__ import annotations

import pytest

from tests.fakes import report
from varstar_preflight.models import (
    DISCLAIMER,
    AuditInput,
    CheckId,
    ServiceCredit,
    Source,
)
from varstar_preflight.report import (
    DATA_SOURCES_URL,
    SHORT_CREDITS,
    SOURCE_TITLES,
    WIDTH,
    format_summary,
)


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


def test_summary_shows_reason_codes() -> None:
    assert "[INPUT_MISSING] no period given" in format_summary(report())


def test_short_credits_name_each_source_and_where_the_full_texts_are() -> None:
    text = format_summary(report())
    credits = text[text.index("DATA CREDITS\n====") : text.index("DISCLAIMER")]
    for citation in report().citations:
        assert f"\n  {SOURCE_TITLES[citation.source]}" in credits
        assert citation.acknowledgment not in credits
    assert "--full-citations" in credits
    assert DATA_SOURCES_URL in credits
    assert "some allow only non-commercial use" in flat(credits)
    assert "DATA ACKNOWLEDGMENTS" not in text


@pytest.mark.parametrize(
    ("services", "name"),
    [
        ((), "the ESA Gaia archive"),
        (("vizier",), "CDS/VizieR"),
        (("irsa", "vizier"), "NASA/IPAC IRSA and CDS/VizieR"),
    ],
)
def test_short_gaia_credit_names_the_release_and_service(
    services: tuple[str, ...], name: str
) -> None:
    via = tuple(
        ServiceCredit(service=s, retrieved="2026-12-02", retrieved_from=("page",))
        for s in services
    )
    citations = tuple(
        c.model_copy(update={"via": via}) if c.source is Source.GAIA else c
        for c in report().citations
    )
    text = flat(format_summary(report(citations=citations)))
    assert f"Gaia DR3: ESA/Gaia/DPAC, via {name} " in text


def test_full_citations_replace_the_short_credits() -> None:
    text = format_summary(report(), full_citations=True)
    assert "DATA CREDITS" not in text
    assert "\nDATA ACKNOWLEDGMENTS\n====" in text
    assert "\nGaia (gaia)\n-----------\n\n  Acknowledgment:\n    thanks gaia\n" in text


def test_every_source_has_a_heading() -> None:
    assert set(SOURCE_TITLES) == set(SHORT_CREDITS) == set(Source)


def test_citations_are_labelled_lists_and_urls_stay_whole() -> None:
    url = "https://example.org/" + "x" * 100
    served = ServiceCredit(
        service="vizier",
        acknowledgment="thanks mirror",
        references=("Mirror Paper",),
        retrieved="2026-12-02",
        retrieved_from=("mirror page",),
    )
    first, *others = report().citations
    citation = first.model_copy(
        update={
            "references": ("Paper A", "Paper B " + "word " * 30),
            "retrieved_from": (url,),
            "via": (served,),
        }
    )
    changed = report(citations=(citation, *others))
    lines = format_summary(changed, full_citations=True).splitlines()
    cite = lines.index("  Please cite:")
    assert lines[cite + 1] == "    - Paper A"
    assert lines[cite + 2].startswith("    - Paper B")
    assert lines[cite + 3].startswith("      word")
    assert f"    - {url}" in lines
    mirror = lines.index("  Served via vizier: acknowledgment:")
    assert lines[mirror + 1] == "    thanks mirror"
    assert "  Served via vizier: credits copied on 2026-12-02 from:" in lines


def test_summary_ends_with_disclaimer_and_is_deterministic() -> None:
    text = format_summary(report())
    assert flat(text).endswith(flat(DISCLAIMER))
    assert text.endswith("\n")
    assert format_summary(report()) == text


def test_summary_lines_fit_the_width() -> None:
    for full in (False, True):
        text = format_summary(report(), full_citations=full)
        assert all(len(line) <= WIDTH for line in text.splitlines())
