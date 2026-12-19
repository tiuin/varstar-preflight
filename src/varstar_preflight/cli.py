"""Command-line wrapper over ``varstar_preflight.api``.

Parses flags, calls the library, writes outputs, sets the exit code. Holds no
check logic and does no catalog I/O. May import only ``varstar_preflight.api``,
``varstar_preflight.report`` and ``varstar_preflight.models``. See AGENTS.md
(Module Boundaries).
"""

from __future__ import annotations

import argparse
import logging
import sys
import textwrap
from collections.abc import Sequence
from importlib import metadata
from pathlib import Path

from varstar_preflight.api import (
    audit,
    data_terms,
)
from varstar_preflight.models import (
    AuditInput,
    AuditReport,
    GaiaRelease,
    Severity,
    Survey,
    VariabilityKind,
    describe_input_error,
)
from varstar_preflight.report import format_summary

logger = logging.getLogger(__name__)

# Exit codes (SPEC 2.1). Part of the CLI contract: changing one is a major bump.
EXIT_OK = 0
EXIT_FAIL = 1
EXIT_INVALID_INPUT = 2
EXIT_INTERNAL_ERROR = 3
EXIT_MANUAL_REVIEW = 4

_LOG_HANDLER_NAME = "varstar_preflight.cli"

DATA_SOURCES_URL = (
    "https://github.com/tiuin/varstar-preflight/blob/main/DATA_SOURCES.md"
)
WIDTH = 88

# Flags whose value may start with "-" (a southern sexagesimal Dec such as
# -45:40:40.8), which argparse would otherwise read as an option.
_SIGNED_VALUE_FLAGS = frozenset({"--ra", "--dec"})


def exit_code(report: AuditReport) -> int:
    """Exit code for a report: ``1`` on any FAIL, ``4`` on MANUAL_REVIEW, else ``0``.

    ``overall_severity`` is the worst finding, so FAIL takes precedence.
    """
    return {
        Severity.FAIL: EXIT_FAIL,
        Severity.MANUAL_REVIEW: EXIT_MANUAL_REVIEW,
    }.get(report.overall_severity, EXIT_OK)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="varstar-preflight",
        description=(
            "Pre-submission checks for a candidate variable star before it "
            "goes to the AAVSO Variable Star Index (VSX). Assistance only: "
            "the report does not decide."
        ),
        epilog=(
            "Exit codes: 0 PASS/WARN/NOT_CHECKED, 1 any FAIL, 4 MANUAL_REVIEW, "
            "2 invalid input, 3 internal error."
        ),
    )
    position = parser.add_argument_group("position (required)")
    position.add_argument(
        "--ra",
        required=True,
        help="ICRS right ascension: decimal degrees, or sexagesimal hours "
        "(08:13:49.44)",
    )
    position.add_argument(
        "--dec",
        required=True,
        help="ICRS declination: decimal degrees, or sexagesimal degrees (-45:40:40.8)",
    )
    position.add_argument(
        "--coord-epoch-mjd-utc",
        type=float,
        help="epoch at which the position is valid, MJD (UTC); default J2000.0",
    )

    magnitudes = parser.add_argument_group(
        "magnitude range (VSX guidelines IV.c): either --max-mag, --min-mag and "
        "--range-band, or --mean-mag, --mean-band, --amplitude-mag and "
        "--amplitude-band"
    )
    magnitudes.add_argument(
        "--max-mag", type=float, help="magnitude at maximum light (brightest)"
    )
    magnitudes.add_argument(
        "--min-mag", type=float, help="magnitude at minimum light (faintest)"
    )
    magnitudes.add_argument("--range-band", help="passband of --max-mag/--min-mag")
    magnitudes.add_argument("--mean-mag", type=float, help="catalogue (mean) magnitude")
    magnitudes.add_argument("--mean-band", help="passband of --mean-mag")
    magnitudes.add_argument("--amplitude-mag", type=float)
    magnitudes.add_argument("--amplitude-band", help="passband of --amplitude-mag")

    candidate = parser.add_argument_group("classification and elements")
    candidate.add_argument(
        "--variability-type", help="VSX variability type, e.g. EA, RRAB, SR"
    )
    candidate.add_argument(
        "--variability-kind",
        choices=[kind.value for kind in VariabilityKind],
        help="periodic candidates also need a period and an epoch",
    )
    candidate.add_argument("--period-days", type=float)
    candidate.add_argument(
        "--ephemeris-epoch-hjd-utc",
        type=float,
        help="full HJD of minimum (eclipsing, rotating, ellipsoidal, RV Tau) or "
        "maximum (pulsating), as VSX expects",
    )
    candidate.add_argument(
        "--peak-epoch-mjd-utc",
        type=float,
        help="observed peak time, MJD (UTC); used for the minor-planet check",
    )

    found = parser.add_argument_group("where the candidate was found")
    photometry = found.add_mutually_exclusive_group()
    photometry.add_argument(
        "--survey",
        choices=[survey.value for survey in Survey],
        help="survey the candidate was found in (sets the blending radius)",
    )
    photometry.add_argument(
        "--radius-arcsec", type=float, help="blending radius, instead of --survey"
    )
    found.add_argument("--survey-id", help="the object's ID in that survey")
    found.add_argument(
        "--references",
        nargs="+",
        metavar="REF",
        help="bibcodes or URLs of the data and papers used",
    )
    found.add_argument(
        "--lightcurve-csv",
        type=Path,
        help="CSV with columns time_mjd_utc, mag[, mag_err]",
    )

    run = parser.add_argument_group("run")
    run.add_argument(
        "--gaia-release", choices=[release.value for release in GaiaRelease]
    )
    network = run.add_mutually_exclusive_group()
    network.add_argument(
        "--online",
        action="store_false",
        dest="offline",
        default=None,
        help="query Gaia, VizieR (VSX) and SkyBoT for data not in the cache, "
        "within the per-service limits (request spacing, daily budget); "
        "needed on every run that may query, and shows the data terms each "
        "time; without it only cached data is used",
    )
    network.add_argument(
        "--offline",
        action="store_true",
        dest="offline",
        default=None,
        help="use cached data only (the default); uncached queries are NOT_CHECKED",
    )
    run.add_argument(
        "--config", type=Path, help="TOML file overriding default thresholds"
    )
    run.add_argument(
        "--json",
        type=Path,
        dest="json_path",
        metavar="PATH",
        help="also write the report as JSON",
    )
    run.add_argument(
        "-v",
        "--verbose",
        action="count",
        default=0,
        help="log more to stderr (-v info, -vv debug)",
    )
    run.add_argument("--version", action="version", version=f"%(prog)s {_version()}")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI; returns the exit code (the console script exits with it)."""
    args = build_parser().parse_args(_join_signed_values(argv))
    _configure_logging(args.verbose)
    fields = {
        name: getattr(args, name)
        for name in AuditInput.model_fields
        if name != "position"
    }
    if args.offline is False:
        # Network access is opted into per run, never remembered (SPEC 2.1):
        # the data terms are shown every time, before anything is sent.
        sys.stdout.write(_terms_notice())
        sys.stdout.flush()
    try:
        report = audit(args.ra, args.dec, config=args.config, **fields)
        if args.json_path is not None:
            _write_json(args.json_path, report)
    except ValueError as exc:
        _error(f"invalid input: {describe_input_error(exc)}")
        return EXIT_INVALID_INPUT
    except NotImplementedError as exc:
        _error(f"not supported yet: {exc}")
        return EXIT_INTERNAL_ERROR
    except Exception:
        logger.exception("internal error; please report it with the command used")
        return EXIT_INTERNAL_ERROR
    sys.stdout.write(format_summary(report))
    return exit_code(report)


def _terms_notice() -> str:
    """The providers' data terms, shown on every --online run (SPEC 2.1)."""
    lines = [
        "--online: data fetched from these services stays under each "
        "provider's terms. In brief:",
    ]
    for name, terms in data_terms().items():
        lines += textwrap.wrap(
            f"{name}: {terms}", WIDTH, initial_indent="  ", subsequent_indent="    "
        )
    lines += textwrap.wrap(
        "You are responsible for following these terms. Full terms and their "
        f"sources: {DATA_SOURCES_URL}",
        WIDTH,
    )
    return "\n".join(lines) + "\n\n"


def _join_signed_values(argv: Sequence[str] | None) -> list[str]:
    """Turn ``--dec -45:40:40.8`` into ``--dec=-45:40:40.8``.

    argparse accepts ``-45.6`` as a value but reads ``-45:40:40.8`` as an
    unknown option.
    """
    args = list(sys.argv[1:] if argv is None else argv)
    joined: list[str] = []
    index = 0
    while index < len(args):
        arg = args[index]
        following = args[index + 1] if index + 1 < len(args) else ""
        if arg in _SIGNED_VALUE_FLAGS and _is_negative_value(following):
            joined.append(f"{arg}={following}")
            index += 2
        else:
            joined.append(arg)
            index += 1
    return joined


def _is_negative_value(arg: str) -> bool:
    return len(arg) > 1 and arg[0] == "-" and (arg[1].isdigit() or arg[1] == ".")


def _write_json(path: Path, report: AuditReport) -> None:
    # newline="\n": identical bytes on every platform (TESTING 7).
    try:
        path.write_text(report.to_json(), encoding="utf-8", newline="\n")
    except OSError as exc:
        raise ValueError(f"cannot write {path}: {exc}") from exc


def _configure_logging(verbosity: int) -> None:
    """Log ``varstar_preflight.*`` to stderr; the only logging setup in the package."""
    level = {0: logging.WARNING, 1: logging.INFO}.get(verbosity, logging.DEBUG)
    package_logger = logging.getLogger("varstar_preflight")
    for handler in list(package_logger.handlers):
        if handler.get_name() == _LOG_HANDLER_NAME:
            package_logger.removeHandler(handler)
    handler = logging.StreamHandler(sys.stderr)
    handler.set_name(_LOG_HANDLER_NAME)
    handler.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))
    package_logger.addHandler(handler)
    package_logger.setLevel(level)


def _error(message: str) -> None:
    sys.stderr.write(f"varstar-preflight: error: {message}\n")


def _version() -> str:
    try:
        return metadata.version("varstar-preflight")
    except metadata.PackageNotFoundError:
        return "unknown (not installed)"
