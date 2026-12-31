"""SkyBoT adapter (TP-10) and SSO_SKYBOT check (TP-17) on synthetic responses.

Responses imitate the SkyBoT plain-text cone-search format, but every value
and object name is invented (``MOCK_OBJ_...``). Requests go through the real
cache and retry client with a scripted transport and a fake clock.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tests.fakes import (
    CONFIG,
    NOW,
    OFFLINE,
    ONLINE,
    EmptyOfflineCache,
    Sent,
    Step,
    client,
    ok,
    rows,
    unavailable,
)
from varstar_preflight import audit
from varstar_preflight.adapters.cache import DiskCache, ResponseError
from varstar_preflight.adapters.http_client import HttpResponse, TransportTimeout
from varstar_preflight.adapters.skybot import SkybotAdapter, parse_skybot_text
from varstar_preflight.checks.sso_skybot import check_sso_skybot, faint_limit_mag
from varstar_preflight.config import load_config
from varstar_preflight.models import (
    CacheStatus,
    CatalogResult,
    Finding,
    QueryContext,
    ReasonCode,
    Severity,
    Source,
    SourceRecord,
    SsoObject,
    Survey,
    Unavailable,
)

HEAD = (
    "# Flag: 1\n# Ticket: 100000000000000001\n"
    "# Num | Name | RA(h) | DE(deg) | Class | Mv | Err(arcsec) | d(arcsec) \n"
)
ROW_NUMBERED = (
    " 900001 | MOCK_OBJ_0001 | 01 59 59.6683 | +12 00 33.030 | MB>Middle"
    " | 18.2 | 0.051 | 33.386 \n"
)
ROW_UNNUMBERED = (
    " - | MOCK_OBJ_0002 | 02 00 08.0082 | -00 30 55.646 | MB>Inner"
    " | 21.5 | 154.065 | 130.006\n"
)


def body(*lines: str) -> str:
    return HEAD + "".join(lines)


def adapter(tmp_path: Path, steps: list[Step]) -> tuple[SkybotAdapter, list[Sent]]:
    polite, transport = client(Source.SKYBOT, steps)
    return SkybotAdapter(DiskCache(tmp_path), polite, CONFIG), transport.sent


def cone(
    skybot: SkybotAdapter, context: QueryContext = ONLINE
) -> CatalogResult[SsoObject] | Unavailable:
    return skybot.cone(
        context, ra_deg=30.0, dec_deg=12.0, radius_arcsec=30.0, epoch_mjd_utc=60000.0
    )


# --- Parsing -----------------------------------------------------------------


def test_rows_are_parsed() -> None:
    first, second = parse_skybot_text(body(ROW_NUMBERED, ROW_UNNUMBERED))
    assert first.name == "(900001) MOCK_OBJ_0001"
    assert first.ra_deg == pytest.approx(15 * (1 + 59 / 60 + 59.6683 / 3600))
    assert first.dec_deg == pytest.approx(12 + 33.030 / 3600)
    assert first.vmag == 18.2
    assert second.name == "MOCK_OBJ_0002"
    assert second.dec_deg == pytest.approx(-(30 / 60 + 55.646 / 3600))


@pytest.mark.parametrize("text", ["", "\n", "# Flag: 0\n# Ticket: 1\n"])
def test_nothing_found_is_empty(text: str) -> None:
    assert parse_skybot_text(text) == ()


def test_missing_magnitude_is_none() -> None:
    (obj,) = parse_skybot_text(body(ROW_NUMBERED.replace("18.2", "-")))
    assert obj.vmag is None


def comet_row(mv: str) -> str:
    return (
        " 999P/Mock | 999P | 01 59 59.6683 | +12 00 33.030 | Comet"
        f" | {mv} | 0.500 | 33.386 \n"
    )


def test_comet_has_its_full_name_and_is_marked() -> None:
    (comet,) = parse_skybot_text(body(comet_row("19.2")))
    assert (comet.name, comet.vmag, comet.is_comet) == ("999P/Mock", 19.2, True)
    (asteroid,) = parse_skybot_text(body(ROW_NUMBERED))
    assert not asteroid.is_comet


def test_zero_magnitude_is_missing_only_for_comets() -> None:
    (comet,) = parse_skybot_text(body(comet_row("0.0")))
    assert comet.vmag is None
    planet = ROW_NUMBERED.replace("MB>Middle", "Planet").replace("18.2", "0.0")
    (obj,) = parse_skybot_text(body(planet))
    assert obj.vmag == 0.0


def test_moon_without_magnitude() -> None:
    row = ROW_NUMBERED.replace("MB>Middle", "Satellite").replace("18.2", "")
    (moon,) = parse_skybot_text(body(row))
    assert (moon.name, moon.vmag) == ("(900001) MOCK_OBJ_0001", None)


@pytest.mark.parametrize(
    "text",
    [
        "<html>unavailable</html>",
        "# Flag: -1\n# Ticket: 1\nBad request: epoch cannot be empty\n",
        "# Flag: 1\n# Ticket: 1\n",
        body().replace("Mv", "V"),
        body(ROW_NUMBERED.replace(" | 33.386", "")),
        body(ROW_NUMBERED.replace("01 59 59.6683", "01h59m59s")),
        body(ROW_NUMBERED.replace("+12 00 33.030", "+12 61 33.030")),
        body(ROW_NUMBERED.replace("+12 00", "+95 00")),
        body(ROW_NUMBERED.replace("MOCK_OBJ_0001", "")),
    ],
)
def test_unexpected_responses_are_rejected(text: str) -> None:
    with pytest.raises(ResponseError):
        parse_skybot_text(text)


# --- Adapter -----------------------------------------------------------------


def test_request_and_record(tmp_path: Path) -> None:
    skybot, sent = adapter(tmp_path, [ok(body(ROW_NUMBERED))])
    result = rows(cone(skybot))
    assert [obj.name for obj in result.rows] == ["(900001) MOCK_OBJ_0001"]
    assert result.record.source is Source.SKYBOT
    assert result.record.release_or_snapshot == "skybot"
    assert result.record.cache_status is CacheStatus.FETCHED
    assert result.record.parameters["epoch_mjd_utc"] == 60000.0
    request = sent[0].request
    assert request.url == "https://ssp.imcce.fr/webservices/skybot/api/conesearch.php"
    assert dict(request.params) == {
        "-ep": "2460000.5",
        "-ra": "30.0",
        "-dec": "12.0",
        "-rd": repr(30.0 / 3600.0),
        "-mime": "text",
        "-output": "object",
        "-loc": "500",
        "-filter": "0",
        "-objFilter": "111",
        "-refsys": "EQJ2000",
        "-from": "varstar-preflight",
    }
    assert sent[0].timeout_s == CONFIG.timeout_s.skybot


def test_no_content_is_an_empty_answer_and_cached(tmp_path: Path) -> None:
    skybot, sent = adapter(tmp_path, [HttpResponse(204, {}, b"")])
    assert rows(cone(skybot)).rows == ()
    again = rows(cone(skybot, OFFLINE))
    assert again.rows == ()
    assert again.record.cache_status is CacheStatus.HIT
    assert len(sent) == 1


@pytest.mark.parametrize(
    ("steps", "code"),
    [
        ([TransportTimeout("slow")] * 3, ReasonCode.TIMEOUT),
        ([HttpResponse(429, {"retry-after": "1"}, b"")] * 3, ReasonCode.RATE_LIMITED),
        ([HttpResponse(503, {}, b"")] * 3, ReasonCode.SERVER_ERROR),
        ([HttpResponse(400, {}, b"# Flag: -1\n")], ReasonCode.BAD_RESPONSE),
    ],
)
def test_failures_are_unavailable(
    tmp_path: Path, steps: list[Step], code: ReasonCode
) -> None:
    skybot, _ = adapter(tmp_path, steps)
    assert unavailable(cone(skybot)).reason_code is code


def test_offline_miss_sends_nothing(tmp_path: Path) -> None:
    skybot, sent = adapter(tmp_path, [])
    assert unavailable(cone(skybot, OFFLINE)).reason_code is ReasonCode.OFFLINE_MISS
    assert sent == []


def test_needs_the_skybot_client(tmp_path: Path) -> None:
    polite, _ = client(Source.VSX, [])
    with pytest.raises(ValueError, match="SkyBoT client"):
        SkybotAdapter(DiskCache(tmp_path), polite, CONFIG)


# --- Check -------------------------------------------------------------------

RA, DEC = 30.0, 12.0


def obj(
    name: str, east_arcsec: float, vmag: float | None = 19.0, is_comet: bool = False
) -> SsoObject:
    return SsoObject(
        name=name,
        ra_deg=RA + east_arcsec / 3600.0,
        dec_deg=DEC,
        vmag=vmag,
        is_comet=is_comet,
    )


def sso(
    objects: tuple[SsoObject, ...],
    status: CacheStatus = CacheStatus.FETCHED,
    faint_limit: float | None = None,
) -> Finding:
    record = SourceRecord(
        source=Source.SKYBOT,
        release_or_snapshot="skybot",
        query_timestamp_utc=NOW,
        cache_status=status,
        attempts=1,
        parameters={},
    )
    return check_sso_skybot(
        ra_deg=RA,
        dec_deg=DEC,
        epoch_mjd_utc=60000.0,
        radius_arcsec=30.0,
        comet_radius_arcsec=600.0,
        skybot=CatalogResult[SsoObject](rows=objects, record=record),
        faint_limit=faint_limit,
        thresholds={},
    )


def test_empty_answer_is_pass_for_known_objects_only() -> None:
    finding = sso(())
    assert finding.severity is Severity.PASS
    assert finding.metrics == {"objects": ()}
    assert "not excluded" in (finding.reason or "")


def test_objects_are_warn_sorted_by_separation() -> None:
    finding = sso((obj("MOCK_OBJ_0002", 20.0, None), obj("MOCK_OBJ_0001", 5.0)))
    assert finding.severity is Severity.WARN
    objects = [dict(o) for o in finding.model_dump(mode="json")["metrics"]["objects"]]
    assert [o["name"] for o in objects] == ["MOCK_OBJ_0001", "MOCK_OBJ_0002"]
    cos_dec = 0.9781476  # cos(12 deg): RA offsets shrink on the sky
    assert objects[0]["sep_arcsec"] == pytest.approx(5.0 * cos_dec, rel=1e-6)
    assert objects[1]["vmag"] is None


def test_stale_empty_answer_is_capped_at_warn() -> None:
    finding = sso((), CacheStatus.STALE_OFFLINE)
    assert finding.severity is Severity.WARN
    assert "expired cache" in (finding.reason or "")


def test_faint_limit_is_the_flux_margin_beyond_the_survey_limit(tmp_path: Path) -> None:
    config = load_config()
    assert faint_limit_mag(Survey.ZTF, config) == pytest.approx(21.0 + 2.5)
    assert faint_limit_mag(Survey.ASAS_SN, config) == pytest.approx(16.5 + 2.5)
    # A ratio above 1 must not make the limit brighter than the survey's.
    override = tmp_path / "ratio.toml"
    override.write_text(
        "flux_ratio_warn = 2.0\nflux_ratio_fail = 3.0\n", encoding="utf-8"
    )
    assert faint_limit_mag(Survey.ZTF, load_config(override)) == 21.0


def test_only_too_faint_objects_pass_and_are_named() -> None:
    finding = sso((obj("FAINT", 5.0, 24.8),), faint_limit=23.5)
    assert finding.severity is Severity.PASS
    assert finding.reason is not None
    assert "fainter than V 23.5" in finding.reason and "FAINT" in finding.reason
    assert [o["name"] for o in finding.metrics["objects"]] == ["FAINT"]  # type: ignore[index, union-attr]


@pytest.mark.parametrize(
    ("vmag", "faint_limit"),
    [
        (23.5, 23.5),  # at the limit
        (None, 23.5),  # magnitude unknown
        (24.8, None),  # no survey given
    ],
)
def test_objects_that_may_matter_still_warn(
    vmag: float | None, faint_limit: float | None
) -> None:
    finding = sso((obj("ROCK", 5.0, vmag),), faint_limit=faint_limit)
    assert finding.severity is Severity.WARN


def test_a_faint_comet_still_warns() -> None:
    finding = sso((obj("COMET", 5.0, 27.9, is_comet=True),), faint_limit=23.5)
    assert finding.severity is Severity.WARN


def test_a_comet_counts_far_out_but_an_asteroid_does_not() -> None:
    finding = sso((obj("ROCK", 60.0, 9.0), obj("COMET", 400.0, is_comet=True)))
    assert finding.severity is Severity.WARN
    assert [o["name"] for o in finding.metrics["objects"]] == ["COMET"]  # type: ignore[index, union-attr]
    assert "Small-Body Identification Tool" in (finding.reason or "")


def test_objects_beyond_their_radius_pass() -> None:
    finding = sso((obj("ROCK", 60.0, 9.0), obj("COMET", 700.0, is_comet=True)))
    assert finding.severity is Severity.PASS
    assert finding.metrics == {"objects": ()}
    assert "can misplace a comet" in (finding.reason or "")


def test_a_comet_close_by_needs_no_position_warning() -> None:
    finding = sso((obj("COMET", 5.0, is_comet=True),))
    assert finding.severity is Severity.WARN
    assert "arcminutes off" not in (finding.reason or "")


def test_bright_object_warns_and_faint_ones_are_kept_apart() -> None:
    finding = sso((obj("FAINT", 5.0, 24.8), obj("BRIGHT", 9.0, 18.0)), faint_limit=23.5)
    assert finding.severity is Severity.WARN
    assert finding.reason is not None
    assert finding.reason.startswith("1 known solar-system object(s)")
    assert finding.reason.index("BRIGHT") < finding.reason.index("FAINT")
    assert len(finding.metrics["objects"]) == 2  # type: ignore[arg-type]


def test_stale_answer_with_only_faint_objects_is_capped_at_warn() -> None:
    finding = sso(
        (obj("FAINT", 5.0, 24.8),), CacheStatus.STALE_OFFLINE, faint_limit=23.5
    )
    assert finding.severity is Severity.WARN


# --- Wiring in audit() -------------------------------------------------------


def test_one_query_covers_the_comet_radius() -> None:
    class Spy(EmptyOfflineCache):
        radius: float | None = None

        def skybot_cone(self, context: QueryContext, **kwargs: Any) -> Any:
            self.radius = kwargs["radius_arcsec"]
            return super().skybot_cone(context, **kwargs)

    services = Spy(CONFIG)
    audit(RA, DEC, peak_epoch_mjd_utc=60000.0, offline=True, now=NOW, services=services)
    assert services.radius == CONFIG.sso_comet_radius_arcsec == 600.0
