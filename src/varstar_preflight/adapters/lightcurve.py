"""The user's light-curve CSV (TP-43, SPEC 2.1 ``lightcurve_csv``).

A user file, not a service answer: anything wrong with it is an input error
and raises ``ValueError`` (AGENTS.md), naming the file and line. Nothing is
guessed: times must already be MJD-UTC, and a column that looks like any
other time scale is refused rather than converted or ignored.
"""

from __future__ import annotations

import csv
import io
import math
import re
from pathlib import Path
from typing import NamedTuple


class LightCurvePoint(NamedTuple):
    """One row of the user's light-curve CSV, as read."""

    time_mjd_utc: float
    mag: float
    mag_err: float | None


TIME_COLUMN = "time_mjd_utc"
MAG_COLUMN = "mag"
MAG_ERR_COLUMN = "mag_err"
REQUIRED_COLUMNS = (TIME_COLUMN, MAG_COLUMN)

# Column names that would be a time on another scale or in another form
# (time_bjd_tdb, hjd, JD, mjd, date_obs, epoch, ...). Matched case-blind.
OTHER_TIME_COLUMN = re.compile(
    r"^(time|date|epoch|t|[hbmr]?jd)(?:[_\W]|$)", re.IGNORECASE
)
# An MJD this large is a JD (MJD = JD - 2400000.5): refuse the 2.4-million-day
# slip instead of accepting a mislabelled time column.
FIRST_JD_AS_MJD = 2400000.5


def read_lightcurve_csv(path: Path) -> tuple[LightCurvePoint, ...]:
    """Every data row of ``path``, in file order.

    UTF-8 (a byte-order mark is allowed), comma-separated, one header row.
    Lines that are blank or start with ``#`` are skipped. Columns: required
    ``time_mjd_utc`` and ``mag``, optional ``mag_err`` (a blank cell is
    missing); other columns are ignored unless they look like a time column.
    """
    where = f"lightcurve_csv {path}"
    try:
        text = path.read_bytes().decode("utf-8-sig")
    except OSError as exc:
        raise ValueError(f"{where}: cannot be read ({exc.strerror or exc})") from exc
    except UnicodeDecodeError as exc:
        raise ValueError(f"{where}: not UTF-8 text ({exc.reason})") from exc
    reader = csv.reader(io.StringIO(text, newline=""))
    header: list[str] | None = None
    columns: dict[str, int] = {}
    points: list[LightCurvePoint] = []
    try:
        for row in reader:
            if not any(cell.strip() for cell in row) or row[0].lstrip().startswith("#"):
                continue
            line = f"{where}, line {reader.line_num}"
            if header is None:
                header = [cell.strip() for cell in row]
                columns = _columns(header, line)
                continue
            if len(row) != len(header):
                raise ValueError(
                    f"{line}: {len(row)} field(s), the header has {len(header)}"
                )
            points.append(_point(row, columns, line))
    except csv.Error as exc:
        raise ValueError(f"{where}, line {reader.line_num}: {exc}") from exc
    if header is None:
        raise ValueError(f"{where}: no header row (need {', '.join(REQUIRED_COLUMNS)})")
    return tuple(points)


def _columns(header: list[str], line: str) -> dict[str, int]:
    seen: set[str] = set()
    for name in header:
        if not name:
            raise ValueError(f"{line}: a header column has no name")
        if name in seen:
            raise ValueError(f"{line}: column {name!r} appears twice")
        seen.add(name)
        if name != TIME_COLUMN and OTHER_TIME_COLUMN.match(name):
            raise ValueError(
                f"{line}: column {name!r} looks like a time column; times must be "
                f"MJD on the UTC scale in {TIME_COLUMN!r} (convert them first: "
                "varstar-preflight does not convert time scales)"
            )
    missing = [name for name in REQUIRED_COLUMNS if name not in seen]
    if missing:
        raise ValueError(
            f"{line}: missing column(s) {', '.join(missing)} "
            f"(the header has {', '.join(header)})"
        )
    return {name: index for index, name in enumerate(header)}


def _point(row: list[str], columns: dict[str, int], line: str) -> LightCurvePoint:
    time = _number(row[columns[TIME_COLUMN]], TIME_COLUMN, line)
    if time is None:
        raise ValueError(f"{line}: {TIME_COLUMN} is empty")
    if time >= FIRST_JD_AS_MJD:
        raise ValueError(
            f"{line}: {TIME_COLUMN} {time} is a Julian Date, not an MJD "
            "(MJD = JD - 2400000.5)"
        )
    mag = _number(row[columns[MAG_COLUMN]], MAG_COLUMN, line)
    if mag is None:
        raise ValueError(f"{line}: {MAG_COLUMN} is empty")
    mag_err = None
    if MAG_ERR_COLUMN in columns:
        mag_err = _number(row[columns[MAG_ERR_COLUMN]], MAG_ERR_COLUMN, line)
        if mag_err is not None and mag_err < 0:
            raise ValueError(f"{line}: {MAG_ERR_COLUMN} {mag_err} is negative")
    return LightCurvePoint(time, mag, mag_err)


def _number(cell: str, column: str, line: str) -> float | None:
    text = cell.strip()
    if not text:
        return None
    try:
        value = float(text)
    except ValueError as exc:
        raise ValueError(f"{line}: {column} {text!r} is not a number") from exc
    if not math.isfinite(value):
        raise ValueError(f"{line}: {column} is {text!r}; NaN and inf are not allowed")
    return value
