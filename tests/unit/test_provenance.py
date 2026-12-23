"""Provenance helpers (TP-12): version, clock seam, parameters, citations."""

from __future__ import annotations

import re
import tomllib
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest

from tests.fakes import NOW, default_findings, finding, record, report
from varstar_preflight.models import (
    CheckId,
    Finding,
    GaiaRelease,
    ParameterValue,
    Source,
)
from varstar_preflight.provenance import (
    canonical_parameters,
    citations_for,
    load_acknowledgments,
    resolve_now,
    tool_version,
)

ROOT = Path(__file__).resolve().parents[2]


def test_tool_version_matches_pyproject() -> None:
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert tool_version() == pyproject["project"]["version"]


def test_injected_now_is_used() -> None:
    assert resolve_now(NOW) is NOW


@pytest.mark.parametrize(
    "now",
    [
        datetime(2026, 12, 1),
        datetime(2026, 12, 1, tzinfo=timezone(timedelta(hours=-5))),
    ],
)
def test_injected_now_must_be_utc(now: datetime) -> None:
    with pytest.raises(ValueError):
        resolve_now(now)


def test_system_now_is_utc() -> None:
    assert resolve_now(None).utcoffset() == timedelta(0)


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (
            {"radius_arcsec": 30.0, "dec_deg": -45.678901234, "ra_deg": 123.4567894},
            {"dec_deg": -45.678901, "ra_deg": 123.456789, "radius_arcsec": 30.0},
        ),
        ({"ra_deg": 359.9999996}, {"ra_deg": 0.0}),  # rounds up to 360: wraps
        ({"center_ra_deg": 360.0}, {"center_ra_deg": 0.0}),
        ({"dec_deg": -0.0000001}, {"dec_deg": 0.0}),  # no negative zero
        ({"radius_arcsec": 1.23456789}, {"radius_arcsec": 1.23456789}),  # not an angle
        (
            {"ra_deg": 12, "flag": True, "ids": (1, 2)},
            {"flag": True, "ids": (1, 2), "ra_deg": 12},
        ),
    ],
)
def test_canonical_parameters(
    given: dict[str, ParameterValue], expected: dict[str, ParameterValue]
) -> None:
    result = canonical_parameters(given, coord_decimals=6)
    assert result == expected
    assert list(result) == sorted(result)
    for value in result.values():
        if isinstance(value, float):
            assert str(value) != "-0.0"
    assert canonical_parameters(result, coord_decimals=6) == result  # idempotent


def test_every_source_has_an_acknowledgment() -> None:
    assert set(load_acknowledgments()) == set(Source)


def test_verified_acknowledgments_match_data_sources_doc() -> None:
    doc = " ".join((ROOT / "DATA_SOURCES.md").read_text(encoding="utf-8").split())
    for source, ack in load_acknowledgments().items():
        assert ack.terms in doc, f"{source}: terms not in DATA_SOURCES.md"
        if ack.verified:
            assert ack.acknowledgment in doc, f"{source}: text not in DATA_SOURCES.md"
            release_refs = [r for e in ack.by_release.values() for r in e.references]
            service_refs = [r for e in ack.by_service.values() for r in e.references]
            for reference in (*ack.references, *release_refs, *service_refs):
                assert reference in doc, (
                    f"{source}: {reference!r} not in DATA_SOURCES.md"
                )
        else:
            assert re.search(r"not yet confirmed", ack.acknowledgment), source


def test_citations_say_when_and_where_their_text_was_read() -> None:
    """Every citation is dated and names its origin; DATA_SOURCES.md links
    each page and gives the date (user request, 2026-12-23)."""
    doc = (ROOT / "DATA_SOURCES.md").read_text(encoding="utf-8")
    for source, ack in load_acknowledgments().items():
        for credit in ack.by_service.values():
            if credit.acknowledgment is not None:
                assert credit.acknowledgment in " ".join(doc.split()), source
        for entry in (ack, *ack.by_release.values(), *ack.by_service.values()):
            assert entry.retrieved in doc, f"{source}: {entry.retrieved} not in the doc"
            for origin in entry.retrieved_from:
                assert origin in doc, f"{source}: {origin} not in DATA_SOURCES.md"


def test_citations_follow_sources_used() -> None:
    acks = load_acknowledgments()
    built = citations_for(default_findings().values(), acks, GaiaRelease.DR3)
    assert [c.source for c in built] == [
        Source.GAIA,
        Source.KNOWN_VARIABLES,
        Source.VSX,
    ]
    assert built[0].acknowledgment == acks[Source.GAIA].acknowledgment
    report(citations=built)  # accepted by the report contract


def test_no_sources_no_citations() -> None:
    findings = [default_findings()[key] for key in list(default_findings())[3:]]
    assert citations_for(findings, load_acknowledgments(), GaiaRelease.DR3) == ()


def test_gaia_citation_follows_the_release() -> None:
    """A DR4 run cites the DR4 paper and ESA's DR4 pages; DR3 keeps its own."""
    acks = load_acknowledgments()
    findings = default_findings().values()
    dr3 = citations_for(findings, acks, GaiaRelease.DR3)[0]
    dr4 = citations_for(findings, acks, GaiaRelease.DR4)[0]
    assert dr3.source is dr4.source is Source.GAIA
    assert dr3.references == acks[Source.GAIA].references
    assert any("Gaia Data Release 4" in ref for ref in dr4.references)
    assert not any("Gaia Data Release 3" in ref for ref in dr4.references)
    assert any("/GDR4/" in page for page in dr4.retrieved_from)
    assert dr4.acknowledgment == dr3.acknowledgment
    assert dr4.terms == dr3.terms
    others = citations_for(findings, acks, GaiaRelease.DR4)[1:]
    assert others == citations_for(findings, acks, GaiaRelease.DR3)[1:]


def test_report_time_is_injected_now() -> None:
    assert report(generated_at_utc=resolve_now(NOW)).generated_at_utc == datetime(
        2026, 12, 1, tzinfo=UTC
    )


def gaia_from(*releases: str) -> list[Finding]:
    """Findings whose Gaia data came with these release strings, one each."""
    return [
        finding(
            CheckId.VSX_CROSSMATCH,
            sources=(
                record(Source.GAIA).model_copy(update={"release_or_snapshot": r}),
            ),
        )
        for r in releases
    ]


def test_a_mirror_that_served_gaia_is_credited() -> None:
    """TP-57: data from VizieR's copy cites CDS/VizieR and the dataset DOI;
    from IRSA, IRSA's sentence and DOI; from the ESA archive, nothing more."""
    acks = load_acknowledgments()
    (esa,) = citations_for(gaia_from("gaiadr3"), acks, GaiaRelease.DR3)
    assert esa.via == ()
    (both,) = citations_for(
        gaia_from("gaiadr3 (vizier.idia.ac.za)", "gaiadr3 (irsa.ipac.caltech.edu)"),
        acks,
        GaiaRelease.DR3,
    )
    assert [credit.service for credit in both.via] == ["irsa", "vizier"]
    irsa, vizier = both.via
    assert irsa.acknowledgment is not None and "NASA/IPAC" in irsa.acknowledgment
    assert any("10.26131/IRSA544" in ref for ref in irsa.references)
    assert vizier.acknowledgment is None
    assert any("CDS/VizieR, catalogue I/355/gaiadr3" in r for r in vizier.references)
