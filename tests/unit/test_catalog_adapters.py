"""VSX (TP-08) and Gaia (TP-09) adapters on synthetic responses.

Responses imitate each service's format but every value and identifier is
invented (``TEST J...`` names, small fake OIDs and Gaia source_ids). Requests
go through the real cache and retry client with a scripted transport and a
fake clock; no socket is opened.
"""

from __future__ import annotations

from pathlib import Path
from urllib.parse import urlsplit

import pytest

from tests.fakes import (
    CONFIG,
    OFFLINE,
    ONLINE,
    client,
    ok,
    rows,
    status,
    unavailable,
)
from varstar_preflight.adapters import gaia as gaia_module
from varstar_preflight.adapters.cache import DiskCache, ResponseError
from varstar_preflight.adapters.gaia import GaiaAdapter, parse_gaia, parse_gaia_csv
from varstar_preflight.adapters.http_client import (
    HttpResponse,
)
from varstar_preflight.adapters.vsx import VsxAdapter, parse_vsx_tsv
from varstar_preflight.config import Config, load_config
from varstar_preflight.models import (
    CacheStatus,
    GaiaRelease,
    GaiaSource,
    ReasonCode,
    Source,
    VsxEntry,
)


def host_of(url: str) -> str | None:
    return urlsplit(url).hostname


VSX_HEAD = (
    "#\n#   VizieR Astronomical Server (synthetic)\n#\n"
    "#RESOURCE=yCat_000000\n#Name: B/vsx\n"
    "#Table\tB_vsx_vsx:\n#Name: B/vsx/vsx\n"
    "#Title: Variable Star indeX, Version 2099-01-01 (synthetic)\n"
)
VSX_COLUMNS = (
    "OID\tName\tV\tRAJ2000\tDEJ2000\tType\tl_Period\tPeriod\tu_Period\n"
    " \t \t \tdeg\tdeg\t \t \td\t \n"
    "--------\t-----\t-\t---------\t---------\t-----\t-\t-------\t-\n"
)


def vsx_body(*rows: str) -> str:
    return VSX_HEAD + ("\n" + VSX_COLUMNS + "\n".join(rows) + "\n" if rows else "")


ROW_PERIODIC = (
    "      11\tTEST J123456.7+123456   \t0\t123.45678\t+12.58222"
    "\tEA   \t \t  0.712345600000\t "
)
ROW_FLAGGED = (
    "      12\tMOCK_OBJ_001\t1\t123.45000\t+12.58000\tUGSS:\t(\t 30.000000000000\t)"
)
ROW_NO_PERIOD = "      13\tMOCK_OBJ_002\t2\t359.99999\t-89.99990\t\t \t \t "


# --- VSX parsing -------------------------------------------------------------


def test_vsx_rows_are_parsed_raw() -> None:
    entries = parse_vsx_tsv(vsx_body(ROW_PERIODIC, ROW_FLAGGED, ROW_NO_PERIOD))
    assert entries == (
        VsxEntry(
            oid=11,
            name="TEST J123456.7+123456",
            variability_flag=0,
            ra_deg=123.45678,
            dec_deg=12.58222,
            variability_type="EA",
            period_days=0.7123456,
        ),
        VsxEntry(
            oid=12,
            name="MOCK_OBJ_001",
            variability_flag=1,
            ra_deg=123.45,
            dec_deg=12.58,
            variability_type="UGSS:",
            period_days=30.0,
            period_limit_flag="(",
            period_uncertainty_flag=")",
        ),
        VsxEntry(
            oid=13,
            name="MOCK_OBJ_002",
            variability_flag=2,
            ra_deg=359.99999,
            dec_deg=-89.9999,
            variability_type=None,
            period_days=None,
        ),
    )


def test_vsx_empty_cone_has_no_header() -> None:
    assert parse_vsx_tsv(vsx_body()) == ()


def test_vsx_ra_360_wraps_to_zero() -> None:
    row = "      14\tMOCK_OBJ_003\t0\t360.00000\t+00.00000\tEW\t \t 0.3\t "
    assert parse_vsx_tsv(vsx_body(row))[0].ra_deg == 0.0


@pytest.mark.parametrize("period", ["0.000000000000", "-1.5"])
def test_vsx_non_positive_period_is_missing(period: str) -> None:
    row = f"      15\tMOCK_OBJ_004\t0\t10.00000\t+10.00000\tEW\t \t{period}\t "
    assert parse_vsx_tsv(vsx_body(row))[0].period_days is None


@pytest.mark.parametrize(
    "text",
    [
        "<html><body>Page unavailable</body></html>",
        "",
        vsx_body(ROW_PERIODIC).replace("RAJ2000", "_RAJ2000"),
        vsx_body(ROW_PERIODIC).replace("\tdeg\tdeg", "\th:m:s\td:m:s"),
        vsx_body(ROW_PERIODIC).replace("--------\t", "========\t"),
        vsx_body("      16\tMOCK_OBJ_005\t0\t10.0"),
        vsx_body(ROW_PERIODIC.replace("      11", "  eleven")),
        vsx_body(ROW_PERIODIC.replace("+12.58222", "+92.00000")),
        vsx_body(ROW_PERIODIC.replace("\t0\t", "\t7\t", 1)),
        vsx_body(ROW_PERIODIC.replace("0.712345600000", "inf")),
        VSX_HEAD + "\nOID\tName\n",
    ],
    ids=[
        "html",
        "empty",
        "renamed-column",
        "sexagesimal-units",
        "no-separator",
        "short-row",
        "bad-oid",
        "dec-out-of-range",
        "unknown-flag",
        "infinite-period",
        "truncated-header",
    ],
)
def test_vsx_unexpected_responses_are_rejected(text: str) -> None:
    with pytest.raises(ResponseError):
        parse_vsx_tsv(text)


# --- VSX adapter -------------------------------------------------------------


def test_vsx_request_and_record(tmp_path: Path) -> None:
    polite, transport = client(Source.VSX, [ok(vsx_body(ROW_PERIODIC))])
    adapter = VsxAdapter(DiskCache(tmp_path), polite, CONFIG)
    result = rows(
        adapter.cone(ONLINE, ra_deg=123.4567891, dec_deg=12.5, radius_arcsec=30.0)
    )
    assert [entry.oid for entry in result.rows] == [11]
    assert result.record.source is Source.VSX
    assert result.record.release_or_snapshot == "vizier:B/vsx/vsx@2099-01-01"
    assert result.record.host == "vizier.cfa.harvard.edu"  # the host that answered
    assert result.record.cache_status is CacheStatus.FETCHED
    assert result.record.attempts == 1
    sent = dict(transport.sent[0].request.params)
    assert transport.sent[0].request.method == "GET"
    assert (
        transport.sent[0].request.url
        == f"https://{CONFIG.mirrors.vizier[0]}/viz-bin/asu-tsv"
    )
    assert sent == {
        "-source": "B/vsx/vsx",
        "-c": "123.456789 +12.5",
        "-c.rs": "30.0",
        "-out": "OID,Name,V,RAJ2000,DEJ2000,Type,l_Period,Period,u_Period",
        "-out.max": "unlimited",
    }


def test_vsx_release_without_version_line() -> None:
    from varstar_preflight.adapters.vsx import vsx_release

    assert vsx_release(vsx_body().replace("Version 2099-01-01 ", "")) == (
        "vizier:B/vsx/vsx"
    )


def test_vsx_release_is_kept_on_cache_hit_and_dropped_on_miss(tmp_path: Path) -> None:
    polite, _ = client(Source.VSX, [ok(vsx_body(ROW_PERIODIC))])
    adapter = VsxAdapter(DiskCache(tmp_path), polite, CONFIG)
    adapter.cone(ONLINE, ra_deg=10.0, dec_deg=10.0, radius_arcsec=30.0)
    hit = rows(adapter.cone(OFFLINE, ra_deg=10.0, dec_deg=10.0, radius_arcsec=30.0))
    assert hit.record.release_or_snapshot == "vizier:B/vsx/vsx@2099-01-01"
    miss = unavailable(
        adapter.cone(OFFLINE, ra_deg=11.0, dec_deg=10.0, radius_arcsec=30.0)
    )
    assert miss.record.release_or_snapshot == "vizier:B/vsx/vsx"


def test_vsx_negative_dec_is_signed(tmp_path: Path) -> None:
    polite, transport = client(Source.VSX, [ok(vsx_body())])
    VsxAdapter(DiskCache(tmp_path), polite, CONFIG).cone(
        ONLINE, ra_deg=0.0, dec_deg=-45.25, radius_arcsec=30.0
    )
    assert dict(transport.sent[0].request.params)["-c"] == "0.0 -45.25"


def test_vsx_second_query_is_a_cache_hit(tmp_path: Path) -> None:
    polite, transport = client(Source.VSX, [ok(vsx_body(ROW_PERIODIC))])
    adapter = VsxAdapter(DiskCache(tmp_path), polite, CONFIG)
    adapter.cone(ONLINE, ra_deg=10.0, dec_deg=10.0, radius_arcsec=30.0)
    again = rows(adapter.cone(ONLINE, ra_deg=10.0, dec_deg=10.0, radius_arcsec=30.0))
    assert again.record.cache_status is CacheStatus.HIT
    assert len(transport.sent) == 1


def test_vsx_offline_miss_sends_nothing(tmp_path: Path) -> None:
    polite, transport = client(Source.VSX, [])
    outcome = unavailable(
        VsxAdapter(DiskCache(tmp_path), polite, CONFIG).cone(
            OFFLINE, ra_deg=10.0, dec_deg=10.0, radius_arcsec=30.0
        )
    )
    assert outcome.reason_code is ReasonCode.OFFLINE_MISS
    assert transport.sent == []


def test_vsx_error_page_is_bad_response(tmp_path: Path) -> None:
    page = HttpResponse(404, {"content-type": "text/html"}, b"<html>unavailable</html>")
    polite, transport = client(Source.VSX, [page] * len(CONFIG.mirrors.vizier))
    outcome = unavailable(
        VsxAdapter(DiskCache(tmp_path), polite, CONFIG).cone(
            ONLINE, ra_deg=10.0, dec_deg=10.0, radius_arcsec=30.0
        )
    )
    assert outcome.reason_code is ReasonCode.BAD_RESPONSE
    assert outcome.record.attempts == len(CONFIG.mirrors.vizier)  # one per mirror
    for host in CONFIG.mirrors.vizier:
        assert f"{host}: vsx answered HTTP 404" in outcome.reason
    assert [host_of(sent.request.url) for sent in transport.sent] == list(
        CONFIG.mirrors.vizier
    )


def test_vsx_falls_back_to_the_next_mirror(tmp_path: Path) -> None:
    """TP-56: an unusable answer from one mirror moves on to the next."""
    page = ok("<html>maintenance</html>")
    hosts = len(CONFIG.mirrors.vizier)
    answers = [page] * (hosts - 1) + [ok(vsx_body(ROW_PERIODIC))]
    polite, transport = client(Source.VSX, answers)
    result = rows(
        VsxAdapter(DiskCache(tmp_path), polite, CONFIG).cone(
            ONLINE, ra_deg=10.0, dec_deg=10.0, radius_arcsec=30.0
        )
    )
    assert [entry.oid for entry in result.rows] == [11]
    assert result.record.attempts == hosts
    assert [host_of(sent.request.url) for sent in transport.sent] == list(
        CONFIG.mirrors.vizier
    )


def test_only_a_known_vizier_host_is_taken_from_an_answer() -> None:
    from varstar_preflight.adapters.vizier import answering_host

    server = "#   VizieR Astronomical Server vizier.cfa.harvard.edu\n"
    assert answering_host(server + vsx_body()) == "vizier.cfa.harvard.edu"
    unknown = "#   VizieR Astronomical Server vizier.example.invalid\n"
    assert answering_host(unknown + vsx_body()) is None


def test_vsx_asks_the_mirrors_in_configured_order(tmp_path: Path) -> None:
    override = tmp_path / "order.toml"
    override.write_text(
        '[mirrors]\nvizier = ["vizier.cds.unistra.fr", "vizier.cfa.harvard.edu"]\n',
        encoding="utf-8",
    )
    polite, transport = client(Source.VSX, [ok(vsx_body(ROW_PERIODIC))])
    VsxAdapter(DiskCache(tmp_path / "cache"), polite, load_config(override)).cone(
        ONLINE, ra_deg=10.0, dec_deg=10.0, radius_arcsec=30.0
    )
    assert [host_of(sent.request.url) for sent in transport.sent] == [
        "vizier.cds.unistra.fr"
    ]


def test_vsx_needs_the_vsx_client(tmp_path: Path) -> None:
    polite, _ = client(Source.GAIA, [])
    with pytest.raises(ValueError, match="VSX client"):
        VsxAdapter(DiskCache(tmp_path), polite, CONFIG)


# --- Gaia parsing ------------------------------------------------------------

GAIA_HEADER = "source_id,ra,dec,ref_epoch,pmra,pmdec,parallax,phot_g_mean_mag\n"
GAIA_FIVE_PARAM = "1,123.45678901234,12.582221234,2016.0,-150.25,40.5,12.75,14.2531\n"
GAIA_TWO_PARAM = "2,123.4571,12.5824,2016.0,,,,20.12\n"
GAIA_NO_G = "3,123.4569,12.5821,2016.0,1.0,-2.0,0.5,\n"


def test_gaia_rows_keep_missing_values_missing() -> None:
    sources = parse_gaia_csv(GAIA_HEADER + GAIA_FIVE_PARAM + GAIA_TWO_PARAM + GAIA_NO_G)
    assert sources[0] == GaiaSource(
        source_id=1,
        ra_deg=123.45678901234,
        dec_deg=12.582221234,
        ref_epoch_jyear=2016.0,
        pmra_mas_yr=-150.25,
        pmdec_mas_yr=40.5,
        parallax_mas=12.75,
        phot_g_mean_mag=14.2531,
    )
    two = sources[1]
    assert (two.pmra_mas_yr, two.pmdec_mas_yr, two.parallax_mas) == (None, None, None)
    assert sources[2].phot_g_mean_mag is None


def test_gaia_nan_is_missing() -> None:
    sources = parse_gaia_csv(GAIA_HEADER + "4,1.0,2.0,2016.0,NaN,nan,,15.0\n")
    assert sources[0].pmra_mas_yr is None
    assert sources[0].pmdec_mas_yr is None


def test_gaia_header_only_is_empty() -> None:
    assert parse_gaia_csv(GAIA_HEADER) == ()


def test_gaia_crlf_line_endings() -> None:
    text = (GAIA_HEADER + GAIA_FIVE_PARAM).replace("\n", "\r\n")
    assert len(parse_gaia_csv(text)) == 1


@pytest.mark.parametrize(
    "text",
    [
        "",
        '<?xml version="1.0"?><VOTABLE/>',
        GAIA_HEADER.replace("ref_epoch", "epoch") + GAIA_FIVE_PARAM,
        GAIA_HEADER + "5,1.0,2.0\n",
        GAIA_HEADER + "5,1.0,2.0,,1,1,1,1\n",
        GAIA_HEADER + "x,1.0,2.0,2016.0,1,1,1,1\n",
        GAIA_HEADER + "5,1.0,2.0,2016.0,inf,1,1,1\n",
        GAIA_HEADER + "5,400.0,2.0,2016.0,1,1,1,1\n",
    ],
    ids=[
        "empty",
        "votable",
        "renamed-column",
        "short-row",
        "missing-ref-epoch",
        "bad-source-id",
        "infinite-pm",
        "ra-out-of-range",
    ],
)
def test_gaia_unexpected_responses_are_rejected(text: str) -> None:
    with pytest.raises(ResponseError):
        parse_gaia_csv(text)


def test_gaia_too_many_rows_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gaia_module, "MAX_ROWS", 2)
    with pytest.raises(ResponseError, match="more than 2"):
        parse_gaia_csv(GAIA_HEADER + GAIA_FIVE_PARAM + GAIA_TWO_PARAM + GAIA_NO_G)


# --- Gaia adapter ------------------------------------------------------------


def gaia_hosts(*hosts: str) -> Config:
    """The default config with ``mirrors.gaia`` set to ``hosts``."""
    mirrors = CONFIG.mirrors.model_copy(update={"gaia": hosts})
    return CONFIG.model_copy(update={"mirrors": mirrors})


ESA_ONLY = gaia_hosts("gea.esac.esa.int")

# A synthetic VizieR I/355/gaiadr3 answer (invented values), in the layout
# the CfA and IDIA mirrors send (checked 2026-12-23).
VIZIER_GAIA_HEAD = (
    "#\n#   VizieR Astronomical Server vizier.cfa.harvard.edu\n#\n"
    "#Coosys\tH_2016.000:\tICRS\n"
    "#Table\tI_355_gaiadr3:\n#Name: I/355/gaiadr3\n"
    "#Column\tSource\t(I19)\tUnique source identifier\n"
    "#Column\tRA_ICRS\t(F15.11)\tRight ascension (ICRS) at Ep=2016.0 (ra)\n"
)
VIZIER_GAIA_ROWS = (
    "Source\tRA_ICRS\tDE_ICRS\tpmRA\tpmDE\tPlx\tGmag\n"
    " \tdeg\tdeg\tmas/yr\tmas/yr\tmas\tmag\n"
    "----\t----\t----\t----\t----\t----\t----\n"
    "2\t123.45710000000\t+12.58240000000\t\t\t\t20.120000\n"
    "1\t123.45678901234\t+12.58222123400\t-150.250\t40.500\t12.7500\t14.253100\n"
)


def test_gaia_hosts_are_asked_in_order_vizier_esa_irsa(tmp_path: Path) -> None:
    """TP-57: VizieR's copy at CfA and IDIA, then ESA, then IRSA."""
    polite, transport = client(
        Source.GAIA, [status(503), status(503), status(503), ok(GAIA_HEADER)]
    )
    GaiaAdapter(DiskCache(tmp_path), polite, CONFIG).cone(
        ONLINE, release=GaiaRelease.DR3, ra_deg=1.0, dec_deg=1.0, radius_arcsec=5.0
    )
    assert [urlsplit(s.request.url).hostname for s in transport.sent] == [
        "vizier.cfa.harvard.edu",
        "vizier.idia.ac.za",
        "gea.esac.esa.int",
        "irsa.ipac.caltech.edu",
    ]
    irsa = dict(transport.sent[3].request.params)["QUERY"]
    assert " FROM gaia_dr3_source " in irsa


def test_gaia_from_vizier(tmp_path: Path) -> None:
    polite, transport = client(Source.GAIA, [ok(VIZIER_GAIA_HEAD + VIZIER_GAIA_ROWS)])
    result = rows(
        GaiaAdapter(DiskCache(tmp_path), polite, CONFIG).cone(
            ONLINE,
            release=GaiaRelease.DR3,
            ra_deg=123.4567891,
            dec_deg=-12.5,
            radius_arcsec=36.0,
        )
    )
    request = transport.sent[0].request
    assert request.url == "https://vizier.cfa.harvard.edu/viz-bin/asu-tsv"
    assert dict(request.params) == {
        "-source": "I/355/gaiadr3",
        "-c": "123.456789 -12.5",
        "-c.rs": "36.0",
        "-out": "Source,RA_ICRS,DE_ICRS,pmRA,pmDE,Plx,Gmag",
        "-out.max": "20001",
    }
    assert [s.source_id for s in result.rows] == [1, 2]  # sorted by source ID
    first, second = result.rows
    assert first.ref_epoch_jyear == 2016.0
    assert first.pmra_mas_yr == -150.25
    assert second.pmra_mas_yr is None and second.parallax_mas is None
    assert result.record.release_or_snapshot == "gaiadr3"
    assert result.record.host == "vizier.cfa.harvard.edu"


def test_gaia_record_names_the_host_from_the_cache(tmp_path: Path) -> None:
    """A TAP answer does not name its host: the cache entry keeps it."""
    polite, _ = client(Source.GAIA, [ok(GAIA_HEADER + GAIA_FIVE_PARAM)])
    cache = DiskCache(tmp_path)
    adapter = GaiaAdapter(cache, polite, gaia_hosts("irsa.ipac.caltech.edu"))
    first = rows(
        adapter.cone(
            ONLINE, release=GaiaRelease.DR3, ra_deg=1.0, dec_deg=1.0, radius_arcsec=5.0
        )
    )
    assert first.record.release_or_snapshot == "gaiadr3"
    assert first.record.host == "irsa.ipac.caltech.edu"
    again = rows(
        adapter.cone(
            OFFLINE, release=GaiaRelease.DR3, ra_deg=1.0, dec_deg=1.0, radius_arcsec=5.0
        )
    )
    assert again.record.cache_status is CacheStatus.HIT
    assert again.record.host == "irsa.ipac.caltech.edu"


def test_gaia_vizier_answer_must_be_at_epoch_2016() -> None:
    other_epoch = VIZIER_GAIA_HEAD.replace("Ep=2016.0", "Ep=2000.0")
    with pytest.raises(ResponseError, match="Ep=2016.0"):
        parse_gaia(other_epoch + VIZIER_GAIA_ROWS)
    with pytest.raises(ResponseError, match="units"):
        parse_gaia(VIZIER_GAIA_HEAD + VIZIER_GAIA_ROWS.replace("mas/yr", "arcsec/yr"))
    assert parse_gaia(VIZIER_GAIA_HEAD) == ()  # an empty cone


def test_gaia_dr4_asks_only_the_esa_archive(tmp_path: Path) -> None:
    polite, transport = client(Source.GAIA, [ok(GAIA_HEADER)])
    GaiaAdapter(DiskCache(tmp_path), polite, CONFIG).cone(
        ONLINE, release=GaiaRelease.DR4, ra_deg=1.0, dec_deg=1.0, radius_arcsec=5.0
    )
    assert [urlsplit(s.request.url).hostname for s in transport.sent] == [
        "gea.esac.esa.int"
    ]
    polite, _ = client(Source.GAIA, [])
    adapter = GaiaAdapter(DiskCache(tmp_path), polite, gaia_hosts("vizier.idia.ac.za"))
    with pytest.raises(ValueError, match="only by gea.esac.esa.int"):
        adapter.cone(
            ONLINE, release=GaiaRelease.DR4, ra_deg=1.0, dec_deg=1.0, radius_arcsec=5.0
        )


def test_gaia_request_and_record(tmp_path: Path) -> None:
    polite, transport = client(Source.GAIA, [ok(GAIA_HEADER + GAIA_FIVE_PARAM)])
    adapter = GaiaAdapter(DiskCache(tmp_path), polite, ESA_ONLY)
    result = rows(
        adapter.cone(
            ONLINE,
            release=GaiaRelease.DR3,
            ra_deg=123.4567891,
            dec_deg=-12.5,
            radius_arcsec=36.0,
        )
    )
    assert [source.source_id for source in result.rows] == [1]
    assert result.record.release_or_snapshot == "gaiadr3"
    assert result.record.cache_status is CacheStatus.FETCHED
    request = transport.sent[0].request
    assert request.method == "POST"
    assert request.url == "https://gea.esac.esa.int/tap-server/tap/sync"
    sent = dict(request.params)
    assert {k: sent[k] for k in ("REQUEST", "LANG", "FORMAT")} == {
        "REQUEST": "doQuery",
        "LANG": "ADQL",
        "FORMAT": "csv",
    }
    assert sent["QUERY"] == (
        "SELECT TOP 20001 source_id, ra, dec, ref_epoch, pmra, pmdec, parallax, "
        "phot_g_mean_mag FROM gaiadr3.gaia_source "
        "WHERE 1 = CONTAINS(POINT('ICRS', ra, dec), "
        "CIRCLE('ICRS', 123.456789, -12.5, 0.01)) ORDER BY source_id"
    )


def test_gaia_dr4_queries_its_own_table(tmp_path: Path) -> None:
    """DR4 is experimental (TP-09) but queried like DR3, from gaiadr4."""
    polite, transport = client(Source.GAIA, [ok(GAIA_HEADER + GAIA_FIVE_PARAM)])
    adapter = GaiaAdapter(DiskCache(tmp_path), polite, ESA_ONLY)
    result = rows(
        adapter.cone(
            ONLINE, release=GaiaRelease.DR4, ra_deg=1.0, dec_deg=1.0, radius_arcsec=5.0
        )
    )
    assert result.record.release_or_snapshot == "gaiadr4"
    assert (
        " FROM gaiadr4.gaia_source " in dict(transport.sent[0].request.params)["QUERY"]
    )


def test_gaia_server_errors_are_retried_then_served(tmp_path: Path) -> None:
    polite, transport = client(
        Source.GAIA,
        [HttpResponse(503, {}, b""), ok(GAIA_HEADER + GAIA_TWO_PARAM)],
    )
    result = rows(
        GaiaAdapter(DiskCache(tmp_path), polite, CONFIG).cone(
            ONLINE, release=GaiaRelease.DR3, ra_deg=1.0, dec_deg=1.0, radius_arcsec=5.0
        )
    )
    assert result.record.attempts == 2
    assert len(transport.sent) == 2


def test_gaia_needs_the_gaia_client(tmp_path: Path) -> None:
    polite, _ = client(Source.VSX, [])
    with pytest.raises(ValueError, match="Gaia client"):
        GaiaAdapter(DiskCache(tmp_path), polite, CONFIG)
