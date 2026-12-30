"""Generate the synthetic golden fixture bundles in ``tests/fixtures/`` (TP-27).

Each bundle is a small invented sky scene: Gaia sources, VSX entries,
known-variable catalog entries and solar-system objects placed by offsets
(arcsec east and north) from a centre, written in each service's response
format (Gaia TAP CSV, VizieR ``asu-tsv``, SkyBoT plain text; an empty SkyBoT
answer is an empty body, as the service's HTTP 204) with a ``manifest.json``
holding checksums and the time each response was "fetched". Every identifier
and value is made up (AGENTS.md, Data Licensing); nothing is derived from real
records. ``tests/golden/test_golden.py`` checks the committed files equal this
script's output. After editing a scene, run::

    .venv/bin/python -m tests.tools.make_fixtures
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURES_DIR = ROOT / "tests" / "fixtures"

GAIA_HEADER = "source_id,ra,dec,ref_epoch,pmra,pmdec,parallax,phot_g_mean_mag"
VSX_RELEASE_DATE = "2099-01-01"  # obviously not a real VizieR table version
RECENT = "2026-11-30T00:00:00Z"  # one day before the cases' now_utc


@dataclass(frozen=True)
class Star:
    """A Gaia source; ``pm`` None means a 2-parameter solution."""

    source_id: int
    east: float
    north: float
    g_mag: float | None = 15.0
    pm: tuple[float, float] | None = (0.0, 0.0)
    parallax: float | None = 1.0


@dataclass(frozen=True)
class Entry:
    """A VSX entry."""

    oid: int
    name: str
    east: float
    north: float
    var_type: str = "EW"
    period: float | None = None
    flag: int = 0


@dataclass(frozen=True)
class Known:
    """An entry of a known-variable catalog; ``table`` is its VizieR table."""

    table: str
    name: str
    east: float
    north: float
    var_type: str = "EW"
    period: float | None = None


# Per table, the columns VizieR returns for the adapter's ``-out`` list, in
# its order (checked against real answers 2026-12-23), and their units.
KNOWN_TABLES = {
    "I/358/vclassre": (
        ("_RAJ2000", "_DEJ2000", "Source", "Class"),
        ("deg", "deg", " ", " "),
    ),
    "J/ApJS/249/18/table2": (
        ("_RAJ2000", "_DEJ2000", "ID", "Per", "Type"),
        ("deg", "deg", " ", "d", " "),
    ),
    "J/AJ/156/241/table4": (
        ("_RAJ2000", "_DEJ2000", "Class", "ATOID"),
        ("deg", "deg", " ", " "),
    ),
    "II/366/catv2021": (
        ("_RAJ2000", "_DEJ2000", "ID", "Per", "Type", "ASASSN-V"),
        ("deg", "deg", " ", "d", " ", " "),
    ),
}


@dataclass(frozen=True)
class Sso:
    """A solar-system object as SkyBoT lists it; ``number`` None if unnumbered."""

    name: str
    east: float
    north: float
    number: int | None = None
    vmag: float | None = 19.5


@dataclass(frozen=True)
class Scene:
    name: str
    description: str
    ra: float
    dec: float
    gaia: tuple[Star, ...] | None = None  # None: no Gaia response
    vsx: tuple[Entry, ...] | None = None  # None: no VSX response
    # None: answered (empty) whenever VSX answered, since both come from
    # VizieR; no response otherwise.
    known: tuple[Known, ...] | None = None
    sso: tuple[Sso, ...] | None = None  # None: no SkyBoT response
    fetched: dict[str, str] = field(default_factory=dict)  # source -> time
    gaia_ref_epoch: float = 2016.0  # DR3; DR4 is 2017.5
    gaia_from_vizier: bool = False  # Gaia DR3 as VizieR's copy answers (TP-57)

    def at(self, east: float, north: float) -> tuple[float, float]:
        ra = self.ra + east / 3600.0 / math.cos(math.radians(self.dec))
        return ra % 360.0, self.dec + north / 3600.0


def gaia_csv(scene: Scene, stars: tuple[Star, ...]) -> str:
    lines = [GAIA_HEADER]
    for star in stars:
        ra, dec = scene.at(star.east, star.north)
        pmra, pmdec = (
            ("", "") if star.pm is None else (repr(star.pm[0]), repr(star.pm[1]))
        )
        parallax = (
            "" if star.pm is None or star.parallax is None else repr(star.parallax)
        )
        g_mag = "" if star.g_mag is None else repr(star.g_mag)
        lines.append(
            f"{star.source_id},{ra:.11f},{dec:.11f},{scene.gaia_ref_epoch!r},"
            f"{pmra},{pmdec},{parallax},{g_mag}"
        )
    return "\n".join(lines) + "\n"


def gaia_vizier_tsv(scene: Scene, stars: tuple[Star, ...]) -> str:
    """Gaia DR3 in the layout VizieR's I/355/gaiadr3 answers with (TP-57)."""
    head = [
        "#",
        "#   VizieR Astronomical Server vizier.cfa.harvard.edu",
        "#",
        "#Coosys\tH_2016.000:\tICRS",
        "#Table\tI_355_gaiadr3:",
        "#Name: I/355/gaiadr3",
        "#Column\tRA_ICRS\t(F15.11)\tRight ascension (ICRS) at Ep=2016.0 (ra)",
        "Source\tRA_ICRS\tDE_ICRS\tpmRA\tpmDE\tPlx\tGmag",
        " \tdeg\tdeg\tmas/yr\tmas/yr\tmas\tmag",
        "-------------------\t---------------\t---------------"
        "\t---------\t---------\t---------\t---------",
    ]
    lines = list(head)
    for star in stars:
        ra, dec = scene.at(star.east, star.north)
        pmra, pmdec = (
            ("", "") if star.pm is None else (f"{star.pm[0]:.3f}", f"{star.pm[1]:.3f}")
        )
        parallax = (
            "" if star.pm is None or star.parallax is None else f"{star.parallax:.4f}"
        )
        g_mag = "" if star.g_mag is None else f"{star.g_mag:.6f}"
        lines.append(
            f"{star.source_id}\t{ra:.11f}\t{dec:+.11f}\t{pmra}\t{pmdec}"
            f"\t{parallax}\t{g_mag}"
        )
    return "\n".join(lines) + "\n"


def vsx_tsv(scene: Scene, entries: tuple[Entry, ...]) -> str:
    head = [
        "#",
        "#   VizieR Astronomical Server (synthetic fixture, not a real response)",
        "#",
        "#Coosys\tJ2000:\teq_FK5 J2000",
        "",
        "#RESOURCE=yCat_000000",
        "#Name: B/vsx",
        "#Table\tB_vsx_vsx:",
        "#Name: B/vsx/vsx",
        f"#Title: Variable Star indeX, Version {VSX_RELEASE_DATE} (synthetic)",
    ]
    if not entries:
        return "\n".join(head) + "\n"
    rows = [
        "OID\tName\tV\tRAJ2000\tDEJ2000\tType\tl_Period\tPeriod\tu_Period",
        " \t \t \tdeg\tdeg\t \t \td\t ",
        "--------\t------------------------------\t-\t---------\t---------"
        "\t------------------------------\t-\t-------------------\t-",
    ]
    for entry in entries:
        ra, dec = scene.at(entry.east, entry.north)
        period = " " * 19 if entry.period is None else f"{entry.period:19.12f}"
        rows.append(
            f"{entry.oid:8d}\t{entry.name:<30}\t{entry.flag}\t{ra:9.5f}\t{dec:+9.5f}"
            f"\t{entry.var_type:<30}\t \t{period}\t "
        )
    return "\n".join([*head, "", *rows]) + "\n"


def known_tsv(scene: Scene, entries: tuple[Known, ...]) -> str:
    lines = [
        "#",
        "#   VizieR Astronomical Server (synthetic fixture, not a real response)",
        "#",
        "#Coosys\tJ2000:\teq_FK5 J2000",
        "#  4 catalogues with potential matches were examined.",
    ]
    for table, (columns, units) in KNOWN_TABLES.items():
        lines += [
            "",
            f"#Table\t{table.replace('/', '_')}:",
            f"#Name: {table}",
            "#Title: synthetic",
        ]
        rows = [entry for entry in entries if entry.table == table]
        if not rows:
            continue
        lines += [
            "\t".join(columns),
            "\t".join(units),
            "\t".join("---" for _ in columns),
        ]
        for entry in rows:
            ra, dec = scene.at(entry.east, entry.north)
            period = "" if entry.period is None else f"{entry.period:.7f}"
            cell = {
                "_RAJ2000": f"{ra:.7f}",
                "_DEJ2000": f"{dec:+.7f}",
                "Source": entry.name,
                "ATOID": entry.name,
                "ASASSN-V": entry.name,
                "ID": entry.name if table == "J/ApJS/249/18/table2" else "1",
                "Class": entry.var_type,
                "Type": entry.var_type,
                "Per": period,
            }
            lines.append("\t".join(cell[column] for column in columns))
    return "\n".join(lines) + "\n"


def _sexagesimal(value: float, sign: bool) -> str:
    prefix = ("-" if value < 0 else "+") if sign else ""
    value = abs(value)
    whole = int(value)
    minutes = int((value - whole) * 60.0)
    seconds = (value - whole - minutes / 60.0) * 3600.0
    return f"{prefix}{whole:02d} {minutes:02d} {seconds:07.4f}"


def skybot_text(scene: Scene, objects: tuple[Sso, ...]) -> str:
    if not objects:
        return ""  # SkyBoT answers HTTP 204 with no body
    lines = [
        "# Flag: 1",
        "# Ticket: 100000000000000000",
        "# Num | Name | RA(h) | DE(deg) | Class | Mv | Err(arcsec) | d(arcsec) ",
    ]
    for obj in objects:
        ra, dec = scene.at(obj.east, obj.north)
        number = "-" if obj.number is None else str(obj.number)
        vmag = "-" if obj.vmag is None else f"{obj.vmag:.1f}"
        sep = math.hypot(obj.east, obj.north)
        lines.append(
            f" {number} | {obj.name} | {_sexagesimal(ra / 15.0, False)} | "
            f"{_sexagesimal(dec, True)} | MB>Middle | {vmag} | 0.050 | {sep:.3f} "
        )
    return "\n".join(lines) + "\n"


SCENES = (
    Scene(
        name="empty",
        description=(
            "Empty offline cache: no responses, so every catalog query is an "
            "offline miss (slice 1)."
        ),
        ra=0.0,
        dec=0.0,
    ),
    Scene(
        name="vsx_known_fail",
        description=(
            "Isolated slow-moving star with a periodic VSX entry 0.4 arcsec "
            "away (category 1, FAIL)."
        ),
        ra=187.25,
        dec=12.5,
        gaia=(Star(1001, 0.0, 0.0, g_mag=13.2, pm=(12.0, -8.0), parallax=2.5),),
        vsx=(
            Entry(900001, "TEST J122900.0+123000", 0.4, 0.0, period=0.3712),
            Entry(
                900002,
                "TEST J122903.0+123040",
                40.0,
                25.0,
                var_type="RRAB",
                period=0.5521,
            ),
        ),
        fetched={"gaia": RECENT, "vsx": RECENT},
    ),
    Scene(
        name="vsx_known_warn",
        description=(
            "Isolated star with a VSX entry 9 arcsec away: within the WARN "
            "radius only (category 1, WARN)."
        ),
        ra=33.75,
        dec=-5.125,
        gaia=(Star(1011, 0.0, 0.0, g_mag=12.1, pm=(-4.0, 6.5)),),
        vsx=(Entry(900011, "TEST J021500.6-050730", 9.0, 0.0, var_type="SR"),),
        fetched={"gaia": RECENT, "vsx": RECENT},
    ),
    Scene(
        name="pm_high",
        description=(
            "High-PM star (2 arcsec/yr): input at its J2000 position, Gaia "
            "and a Gaia-era VSX entry 32 arcsec away at epoch 2016 "
            "(category 2, match only after propagation)."
        ),
        ra=210.5,
        dec=-33.25,
        gaia=(Star(1021, 4.8, 32.0, g_mag=11.4, pm=(300.0, 2000.0), parallax=40.0),),
        vsx=(
            Entry(
                900021, "TEST J140200.4-331428", 4.8, 32.0, var_type="BY", period=3.217
            ),
        ),
        fetched={"gaia": RECENT, "vsx": RECENT},
    ),
    Scene(
        name="clean_isolated",
        description=(
            "Isolated star; the only VSX entry is 50 arcsec away "
            "(clean negative for VSX_CROSSMATCH)."
        ),
        ra=95.75,
        dec=41.5,
        gaia=(
            Star(1031, 0.0, 0.0, g_mag=13.8, pm=(2.5, -1.5)),
            Star(1032, -35.0, 20.0, g_mag=17.9),
        ),
        vsx=(
            Entry(
                900031, "TEST J062302.6+413050", 0.0, 50.0, var_type="EA", period=2.4413
            ),
        ),
        fetched={"gaia": RECENT, "vsx": RECENT},
    ),
    Scene(
        name="clean_isolated_dr4",
        description=(
            "Gaia DR4 (experimental, ref_epoch 2017.5): an isolated star "
            "moving (150, -90) mas/yr, 3.1 arcsec from its J2000 position by "
            "2017.5, so it is found only by propagating from DR4's epoch."
        ),
        ra=95.75,
        dec=41.5,
        gaia=(
            Star(1301, 2.625, -1.575, g_mag=13.8, pm=(150.0, -90.0), parallax=4.0),
            Star(1302, -35.0, 20.0, g_mag=17.9),
        ),
        vsx=(),
        fetched={"gaia": RECENT, "vsx": RECENT},
        gaia_ref_epoch=2017.5,
    ),
    Scene(
        name="clean_isolated_vizier_gaia",
        description=(
            "As clean_isolated, with Gaia DR3 answered by VizieR's copy "
            "(I/355/gaiadr3) at CfA instead of the ESA archive (TP-57)."
        ),
        ra=95.75,
        dec=41.5,
        gaia=(
            Star(1031, 0.0, 0.0, g_mag=13.8, pm=(2.5, -1.5)),
            Star(1032, -35.0, 20.0, g_mag=17.9),
        ),
        vsx=(
            Entry(
                900031, "TEST J062302.6+413050", 0.0, 50.0, var_type="EA", period=2.4413
            ),
        ),
        fetched={"gaia": RECENT, "vsx": RECENT},
        gaia_from_vizier=True,
    ),
    Scene(
        name="clean_isolated_stale_vsx",
        description=(
            "As clean_isolated, but the VSX response is 60 days old, past "
            "its 7-day TTL (category 9, STALE_OFFLINE)."
        ),
        ra=95.75,
        dec=41.5,
        gaia=(Star(1031, 0.0, 0.0, g_mag=13.8, pm=(2.5, -1.5)),),
        vsx=(
            Entry(
                900031, "TEST J062302.6+413050", 0.0, 50.0, var_type="EA", period=2.4413
            ),
        ),
        fetched={"gaia": RECENT, "vsx": "2026-10-02T00:00:00Z"},
    ),
    Scene(
        name="target_none",
        description="No Gaia source within 2 arcsec of the input (category 8, NONE).",
        ra=301.0,
        dec=22.75,
        gaia=(Star(1041, 5.0, 0.0, g_mag=16.2),),
        vsx=(),
        fetched={"gaia": RECENT, "vsx": RECENT},
    ),
    Scene(
        name="target_ambiguous",
        description=(
            "Two Gaia sources 0.3 and 0.6 arcsec from the input "
            "(category 8, AMBIGUOUS)."
        ),
        ra=268.5,
        dec=-28.0,
        gaia=(
            Star(1051, 0.3, 0.0, g_mag=15.1),
            Star(1052, -0.6, 0.0, g_mag=15.4),
        ),
        vsx=(),
        fetched={"gaia": RECENT, "vsx": RECENT},
    ),
    Scene(
        name="target_pm_unknown",
        description=(
            "Nearest Gaia source is a 2-parameter solution with no proper "
            "motion (category 8, PM_UNKNOWN)."
        ),
        ra=45.5,
        dec=60.25,
        gaia=(Star(1061, 0.5, 0.0, g_mag=19.3, pm=None),),
        vsx=(),
        fetched={"gaia": RECENT, "vsx": RECENT},
    ),
    Scene(
        name="vsx_unreachable",
        description=(
            "Gaia cached; no VSX response, so an online VSX query finds no "
            "service (category 7, SERVER_ERROR)."
        ),
        ra=150.125,
        dec=2.5,
        gaia=(Star(1071, 0.0, 0.0, g_mag=14.4, pm=(-7.0, 3.0)),),
        fetched={"gaia": RECENT},
    ),
    Scene(
        name="psf_blend_fail",
        description=(
            "A brighter Gaia neighbor 1.5 arcsec from the target, inside the "
            "ZTF aperture (category 3, FAIL)."
        ),
        ra=122.375,
        dec=-12.875,
        gaia=(
            Star(1081, 0.0, 0.0, g_mag=15.0, pm=(5.0, -3.0)),
            Star(1082, 1.5, 0.0, g_mag=14.6, pm=(-1.0, 2.0)),
        ),
        vsx=(),
        fetched={"gaia": RECENT, "vsx": RECENT},
    ),
    Scene(
        name="psf_outer_neighbor",
        description=(
            "A brighter Gaia neighbor 2.5 arcsec from the target, inside the "
            "ZTF blending radius but outside its aperture (category 3, WARN)."
        ),
        ra=122.375,
        dec=-12.875,
        gaia=(
            Star(1081, 0.0, 0.0, g_mag=15.0, pm=(5.0, -3.0)),
            Star(1082, 2.5, 0.0, g_mag=14.6, pm=(-1.0, 2.0)),
        ),
        vsx=(),
        fetched={"gaia": RECENT, "vsx": RECENT},
    ),
    Scene(
        name="psf_neighbor_source",
        description=(
            "A faint Gaia neighbor 20 arcsec away (inside the ASAS-SN radius) "
            "that could produce a small amplitude; a bright star 45 arcsec "
            "away lies outside it (category 3, WARN)."
        ),
        ra=255.625,
        dec=48.125,
        gaia=(
            Star(1091, 0.0, 0.0, g_mag=12.0, pm=(-3.0, -9.0)),
            Star(1092, 0.0, 20.0, g_mag=15.0, pm=(1.5, 0.5)),
            Star(1093, -45.0, 0.0, g_mag=10.0, pm=(0.5, 1.0)),
        ),
        vsx=(),
        fetched={"gaia": RECENT, "vsx": RECENT},
    ),
    Scene(
        name="sso_hit",
        description=(
            "Isolated star with no VSX entry; SkyBoT lists a numbered asteroid "
            "12 arcsec away and an unnumbered one 25 arcsec away at the peak "
            "epoch (category 7, WARN)."
        ),
        ra=15.25,
        dec=5.5,
        gaia=(Star(1101, 0.0, 0.0, g_mag=14.9, pm=(6.0, -2.0)),),
        vsx=(),
        sso=(
            Sso("MOCK_OBJ_0002", -20.0, 15.0, vmag=None),
            Sso("MOCK_OBJ_0001", 12.0, 0.0, number=900001, vmag=18.7),
        ),
        fetched={"gaia": RECENT, "vsx": RECENT, "skybot": RECENT},
    ),
    Scene(
        name="clean_all",
        description=(
            "Isolated star, nothing in VSX, no Gaia neighbor within 30 arcsec "
            "and no known solar-system object (category 5, clean negative)."
        ),
        ra=330.75,
        dec=-62.5,
        gaia=(
            Star(1111, 0.0, 0.0, g_mag=13.1, pm=(-11.0, 4.0)),
            Star(1112, 40.0, -10.0, g_mag=18.6, pm=(0.5, 0.5)),
        ),
        vsx=(),
        sso=(),
        fetched={"gaia": RECENT, "vsx": RECENT, "skybot": RECENT},
    ),
    Scene(
        name="sso_unreachable",
        description=(
            "Gaia and VSX cached; no SkyBoT response, so an online SkyBoT "
            "query finds no service (category 7, SERVER_ERROR)."
        ),
        ra=75.5,
        dec=18.25,
        gaia=(Star(1121, 0.0, 0.0, g_mag=12.7, pm=(3.0, 3.0)),),
        vsx=(),
        fetched={"gaia": RECENT, "vsx": RECENT},
    ),
    Scene(
        name="psf_missing_g",
        description=(
            "A Gaia neighbor 3 arcsec away, inside the ZTF radius, with no G "
            "magnitude: its flux is unknown (category 3, MANUAL_REVIEW)."
        ),
        ra=212.375,
        dec=7.625,
        gaia=(
            Star(1131, 0.0, 0.0, g_mag=15.2, pm=(4.0, -6.0)),
            Star(1132, 0.0, 3.0, g_mag=None, pm=(1.0, 1.0)),
        ),
        vsx=(),
        sso=(),
        fetched={"gaia": RECENT, "vsx": RECENT, "skybot": RECENT},
    ),
    Scene(
        name="psf_summed_neighbors",
        description=(
            "Two Gaia neighbors inside the ASAS-SN radius, each 3 mag fainter "
            "than the target: each ratio (0.063) is below WARN, their sum "
            "(0.126) is not (category 3, WARN)."
        ),
        ra=58.875,
        dec=-41.25,
        gaia=(
            Star(1141, 0.0, 0.0, g_mag=12.0, pm=(-2.0, 7.0)),
            Star(1142, 15.0, 0.0, g_mag=15.0, pm=(0.5, -0.5)),
            Star(1143, -10.0, 18.0, g_mag=15.0, pm=(1.0, 0.0)),
        ),
        vsx=(),
        sso=(),
        fetched={"gaia": RECENT, "vsx": RECENT, "skybot": RECENT},
    ),
    Scene(
        name="alias_window_sidereal",
        description=(
            "A VSX entry with a 0.3 d period 8 arcsec from the target (a WARN "
            "match), for a candidate period at its sidereal-day window alias "
            "(category 4, MANUAL_REVIEW)."
        ),
        ra=161.125,
        dec=-20.75,
        gaia=(Star(1151, 0.0, 0.0, g_mag=13.5, pm=(-5.0, 2.0)),),
        vsx=(
            Entry(900151, "TEST J104430.0-204452", 8.0, 0.0, var_type="EW", period=0.3),
        ),
        sso=(),
        fetched={"gaia": RECENT, "vsx": RECENT, "skybot": RECENT},
    ),
    Scene(
        name="clean_high_pm",
        description=(
            "A 290 mas/yr star, given at its J2000 position 4.7 arcsec from "
            "its Gaia 2016 position; nothing in VSX, no neighbor, no known "
            "solar-system object (category 5, high-PM clean negative)."
        ),
        ra=243.625,
        dec=-3.375,
        gaia=(
            Star(1161, 2.4, -4.0, g_mag=13.6, pm=(150.0, -250.0), parallax=25.0),
            Star(1162, -50.0, 30.0, g_mag=18.2),
        ),
        vsx=(),
        sso=(),
        fetched={"gaia": RECENT, "vsx": RECENT, "skybot": RECENT},
    ),
    Scene(
        name="clean_crowded_benign",
        description=(
            "A bright target with six G = 17.5 neighbors inside the ASAS-SN "
            "radius: crowded, but their summed flux ratio (0.015) is far below "
            "WARN (category 5, crowded clean negative)."
        ),
        ra=271.25,
        dec=-24.125,
        gaia=(
            Star(1171, 0.0, 0.0, g_mag=11.0, pm=(1.5, -4.5)),
            Star(1172, 10.0, 5.0, g_mag=17.5, pm=(0.2, 0.1)),
            Star(1173, -12.0, 8.0, g_mag=17.5, pm=(-0.3, 0.4)),
            Star(1174, 4.0, -20.0, g_mag=17.5, pm=(0.0, -0.6)),
            Star(1175, -18.0, -15.0, g_mag=17.5, pm=(0.7, 0.2)),
            Star(1176, 22.0, 14.0, g_mag=17.5, pm=(-0.1, -0.1)),
            Star(1177, -6.0, 25.0, g_mag=17.5, pm=(0.4, 0.3)),
        ),
        vsx=(),
        sso=(),
        fetched={"gaia": RECENT, "vsx": RECENT, "skybot": RECENT},
    ),
    Scene(
        name="clean_nearby_vsx",
        description=(
            "Isolated star with a periodic VSX entry 22 arcsec away, beyond "
            "the WARN radius, so it is not a match (category 5, clean "
            "negative)."
        ),
        ra=12.875,
        dec=33.5,
        gaia=(Star(1181, 0.0, 0.0, g_mag=13.4, pm=(9.0, -3.0)),),
        vsx=(
            Entry(
                900181,
                "TEST J005132.0+333022",
                0.0,
                22.0,
                var_type="RRC",
                period=0.3311,
            ),
        ),
        sso=(),
        fetched={"gaia": RECENT, "vsx": RECENT, "skybot": RECENT},
    ),
    Scene(
        name="known_variables_hit",
        description=(
            "Isolated star not in VSX but listed in three known-variable "
            "catalogs: Gaia DR3 variability (two classifier rows), ZTF 0.8 "
            "arcsec and ASAS-SN 3 arcsec away (TP-45, WARN)."
        ),
        ra=88.125,
        dec=-7.375,
        gaia=(Star(1191, 0.0, 0.0, g_mag=13.9, pm=(3.0, -2.0)),),
        vsx=(),
        known=(
            Known("I/358/vclassre", "1191", 0.0, 0.0, var_type="ECL"),
            Known("I/358/vclassre", "1191", 0.0, 0.0, var_type="RS"),
            Known("J/ApJS/249/18/table2", "TEST-ZTF-0001", 0.8, 0.0, period=0.3712),
            Known("II/366/catv2021", "TEST-ASASSN-0001", 0.0, 3.0, period=0.37121),
        ),
        sso=(),
        fetched={"gaia": RECENT, "vsx": RECENT, "skybot": RECENT},
    ),
)


def bundle_files(scene: Scene) -> dict[str, str]:
    """File name -> content, manifest included."""
    files: dict[str, str] = {}
    responses: dict[str, dict[str, str]] = {}
    if scene.gaia is not None:
        gaia_file = "gaia.tsv" if scene.gaia_from_vizier else "gaia.csv"
        files[gaia_file] = (
            gaia_vizier_tsv(scene, scene.gaia)
            if scene.gaia_from_vizier
            else gaia_csv(scene, scene.gaia)
        )
        responses["gaia"] = {
            "file": gaia_file,
            "fetched_at_utc": scene.fetched["gaia"],
        }
    if scene.vsx is not None:
        files["vsx.tsv"] = vsx_tsv(scene, scene.vsx)
        responses["vsx"] = {"file": "vsx.tsv", "fetched_at_utc": scene.fetched["vsx"]}
    known = (
        scene.known
        if scene.known is not None
        else (() if scene.vsx is not None else None)
    )
    if known is not None:
        files["known_variables.tsv"] = known_tsv(scene, known)
        responses["known_variables"] = {
            "file": "known_variables.tsv",
            "fetched_at_utc": scene.fetched.get(
                "known_variables", scene.fetched["vsx"]
            ),
        }
    if scene.sso is not None:
        files["skybot.txt"] = skybot_text(scene, scene.sso)
        responses["skybot"] = {
            "file": "skybot.txt",
            "fetched_at_utc": scene.fetched["skybot"],
        }
    manifest: dict[str, object] = {
        "description": scene.description,
        "files": {
            name: hashlib.sha256(text.encode("utf-8")).hexdigest()
            for name, text in sorted(files.items())
        },
        "synthetic": True,
    }
    if responses:
        manifest["responses"] = responses
    files["manifest.json"] = json.dumps(manifest, sort_keys=True, indent=2) + "\n"
    return files


def generated() -> dict[str, str]:
    """Path below ``tests/fixtures/`` -> exact content."""
    return {
        f"{scene.name}/{name}": text
        for scene in SCENES
        for name, text in bundle_files(scene).items()
    }


def main() -> None:
    for relative, text in generated().items():
        path = FIXTURES_DIR / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
        print(path.relative_to(ROOT))


if __name__ == "__main__":
    main()
