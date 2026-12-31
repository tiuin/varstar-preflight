"""KNOWN_VARIABLES: the VizieR adapter for the four catalogs and the check
(SPEC 3.2 #7, TP-45). Answers are synthetic, in the format of real ones
(checked against the CfA and IDIA mirrors 2026-12-23)."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.fakes import (
    CONFIG,
    ONLINE,
    client,
    ok,
    record,
    rows,
    status,
    unavailable,
)
from tests.golden.runner import CASES_DIR, case_input, load_case, services_for
from tests.tools.make_fixtures import Known, Scene, known_tsv
from varstar_preflight import audit
from varstar_preflight.adapters.cache import DiskCache, ResponseError
from varstar_preflight.adapters.known_variables import (
    CATALOG,
    KnownVariablesAdapter,
    parse_known_variables_tsv,
)
from varstar_preflight.adapters.vizier import answering_host
from varstar_preflight.checks.known_variables import check_known_variables
from varstar_preflight.models import (
    CacheStatus,
    CatalogResult,
    CheckId,
    Finding,
    KnownVariable,
    ReasonCode,
    Severity,
    Source,
)

SCENE = Scene(name="unit", description="unit", ra=88.125, dec=-7.375)
GAIA_ROWS = (
    Known("I/358/vclassre", "1191", 0.0, 0.0, var_type="ECL"),
    Known("I/358/vclassre", "1191", 0.0, 0.0, var_type="RS"),
)
ZTF = Known("J/ApJS/249/18/table2", "TEST-ZTF-0001", 0.8, 0.0, period=0.3712)
ATLAS = Known("J/AJ/156/241/table4", "TEST-ATLAS-0001", 0.0, -5.0, var_type="dubious")
ASASSN = Known("II/366/catv2021", "TEST-ASASSN-0001", 0.0, 3.0, period=0.37121)
ALL = (*GAIA_ROWS, ZTF, ATLAS, ASASSN)


def answer(entries: tuple[Known, ...] = ALL) -> str:
    return known_tsv(SCENE, entries)


# --- Adapter -----------------------------------------------------------------


def test_one_request_covers_the_four_tables(tmp_path: Path) -> None:
    polite, transport = client(Source.KNOWN_VARIABLES, [ok(answer())])
    adapter = KnownVariablesAdapter(DiskCache(tmp_path), polite, CONFIG)
    result = rows(
        adapter.cone(ONLINE, ra_deg=88.125, dec_deg=-7.375, radius_arcsec=16.0)
    )
    assert len(transport.sent) == 1
    sent = dict(transport.sent[0].request.params)
    assert sent == {
        "-source": "I/358/vclassre J/ApJS/249/18/table2 J/AJ/156/241/table4 "
        "II/366/catv2021",
        "-c": "88.125 -7.375",
        "-c.rs": "16.0",
        "-out": "_RAJ,_DEJ,Source,Class,ID,Per,Type,ATOID,ASASSN-V",
        "-out.max": "unlimited",
    }
    assert transport.sent[0].request.url == (
        f"https://{CONFIG.mirrors.vizier[0]}/viz-bin/asu-tsv"
    )
    assert result.record.source is Source.KNOWN_VARIABLES
    assert result.record.release_or_snapshot == CATALOG
    assert result.record.cache_status is CacheStatus.FETCHED
    assert [(row.catalog, row.name) for row in result.rows] == [
        ("I/358/vclassre", "1191"),
        ("I/358/vclassre", "1191"),
        ("J/ApJS/249/18/table2", "TEST-ZTF-0001"),
        ("J/AJ/156/241/table4", "TEST-ATLAS-0001"),
        ("II/366/catv2021", "TEST-ASASSN-0001"),
    ]


def test_rows_keep_type_and_period_as_given() -> None:
    by_name = {row.name: row for row in parse_known_variables_tsv(answer())}
    assert by_name["TEST-ZTF-0001"].period_days == pytest.approx(0.3712)
    assert by_name["TEST-ZTF-0001"].variability_type == "EW"
    assert by_name["TEST-ATLAS-0001"].period_days is None  # ATLAS: no single period
    assert by_name["TEST-ATLAS-0001"].variability_type == "dubious"
    assert by_name["1191"].period_days is None


def test_an_empty_cone_lists_every_table_with_no_rows() -> None:
    assert parse_known_variables_tsv(answer(())) == ()


def test_the_answering_mirror_is_read_from_the_answer() -> None:
    text = answer().replace(
        "#   VizieR Astronomical Server (synthetic fixture, not a real response)",
        "#   VizieR Astronomical Server vizier.idia.ac.za",
    )
    assert answering_host(text) == "vizier.idia.ac.za"
    assert answering_host(answer()) is None


@pytest.mark.parametrize(
    "broken",
    [
        lambda text: text.replace("#Table\tII_366_catv2021:", "#Table\tII_999_x:"),
        lambda text: text.replace("ASASSN-V", "ASASSN_NAME", 1),
        lambda text: text.replace("deg\tdeg\t \td\t \t ", "arcsec\tdeg\t \td\t \t "),
        lambda text: text.replace("\td\t", "\th\t", 1),
        lambda text: text.replace("TEST-ZTF-0001", " "),
        lambda text: text.replace("0.3712000", "fast"),
        lambda text: "rows before any table\n" + text,
        lambda text: "<html>error page</html>",
    ],
)
def test_unexpected_answers_are_response_errors(broken: object) -> None:
    assert callable(broken)
    with pytest.raises(ResponseError):
        parse_known_variables_tsv(broken(answer()))


def test_an_unreadable_answer_is_bad_response(tmp_path: Path) -> None:
    hosts = len(CONFIG.mirrors.vizier)
    polite, _ = client(Source.KNOWN_VARIABLES, [ok("<html>error</html>")] * hosts)
    adapter = KnownVariablesAdapter(DiskCache(tmp_path), polite, CONFIG)
    outcome = adapter.cone(ONLINE, ra_deg=1.0, dec_deg=2.0, radius_arcsec=16.0)
    assert unavailable(outcome).reason_code is ReasonCode.BAD_RESPONSE


def test_a_server_error_is_unavailable(tmp_path: Path) -> None:
    polite, _ = client(Source.KNOWN_VARIABLES, [status(503)] * 9)
    adapter = KnownVariablesAdapter(DiskCache(tmp_path), polite, CONFIG)
    outcome = adapter.cone(ONLINE, ra_deg=1.0, dec_deg=2.0, radius_arcsec=16.0)
    assert unavailable(outcome).reason_code is ReasonCode.SERVER_ERROR


def test_the_adapter_needs_its_own_client(tmp_path: Path) -> None:
    polite, _ = client(Source.VSX, [])
    with pytest.raises(ValueError, match="own client"):
        KnownVariablesAdapter(DiskCache(tmp_path), polite, CONFIG)


# --- Check -------------------------------------------------------------------


def check(
    entries: tuple[Known, ...], cache_status: CacheStatus = CacheStatus.HIT
) -> Finding:
    catalogs: CatalogResult[KnownVariable] = CatalogResult(
        rows=parse_known_variables_tsv(answer(entries)),
        record=record(Source.KNOWN_VARIABLES, cache_status),
    )
    found = check_known_variables(
        ra_deg=SCENE.ra,
        dec_deg=SCENE.dec,
        centre="the target's Gaia position",
        radius_arcsec=16.0,
        catalogs=catalogs,
        records=(catalogs.record, record(Source.GAIA)),
        thresholds={"known_variables_radius_arcsec": 16.0},
    )
    assert found.check_id is CheckId.KNOWN_VARIABLES
    return found


def test_entries_warn_nearest_first_with_gaia_classes_merged() -> None:
    found = check(ALL)
    assert found.severity is Severity.WARN
    entries = found.metrics["entries"]
    assert isinstance(entries, tuple)
    assert [(e["catalog"], e["variability_type"]) for e in entries] == [
        ("I/358/vclassre", "ECL/RS"),
        ("J/ApJS/249/18/table2", "EW"),
        ("II/366/catv2021", "EW"),
        ("J/AJ/156/241/table4", "dubious"),
    ]
    assert (found.reason or "").startswith("3 known-variable catalog entries")
    assert "1 that ATLAS itself calls dubious" in (found.reason or "")
    assert found.metrics["n_entries"] == 4
    assert [round(e["sep_arcsec"], 1) for e in entries] == [0.0, 0.8, 3.0, 5.0]
    assert "SIMBAD" in (found.reason or "")
    sources = [r.source for r in found.provenance.sources]
    assert sources == [Source.GAIA, Source.KNOWN_VARIABLES]


def test_only_dubious_atlas_entries_pass_and_are_named() -> None:
    found = check((ATLAS,))
    assert found.severity is Severity.PASS
    assert found.metrics["n_entries"] == 1
    assert "apart from doubtful ones" in (found.reason or "")
    assert "TEST-ATLAS-0001 (dubious)" in (found.reason or "")


def test_other_atlas_classes_still_warn() -> None:
    entry = Known("J/AJ/156/241/table4", "TEST-ATLAS-0002", 0.0, 5.0, var_type="IRR")
    assert check((entry,)).severity is Severity.WARN


def test_no_entry_passes_but_says_what_was_not_searched() -> None:
    found = check(())
    assert found.severity is Severity.PASS
    assert found.metrics == {"n_entries": 0, "entries": ()}
    assert "SIMBAD and the wider literature were not searched" in (found.reason or "")


def test_a_stale_answer_never_passes() -> None:
    found = check((), CacheStatus.STALE_OFFLINE)
    assert found.severity is Severity.WARN
    assert "expired cache entry" in (found.reason or "")


# --- Search centre (api) -----------------------------------------------------


@pytest.mark.parametrize(
    ("case_id", "on_gaia"),
    [("pm_high_001", True), ("target_none_001", False)],
)
def test_the_cone_is_centred_on_the_gaia_target_else_the_input(
    case_id: str, on_gaia: bool
) -> None:
    """The catalogs' epochs are near Gaia's, so a fast mover is searched at
    its Gaia position, not at an old input position (SPEC 3.2 #7)."""
    case = load_case(CASES_DIR / f"{case_id}.yaml")
    report = audit(**case_input(case), now=case.now_utc, services=services_for(case))
    found = next(f for f in report.findings if f.check_id is CheckId.KNOWN_VARIABLES)
    query = next(
        r for r in found.provenance.sources if r.source is Source.KNOWN_VARIABLES
    )
    given = report.input_summary.input.position
    centre = (query.parameters["ra_deg"], query.parameters["dec_deg"])
    assert (centre != (given.ra_deg, given.dec_deg)) is on_gaia
    assert ("Gaia position" in (found.reason or "")) is on_gaia
