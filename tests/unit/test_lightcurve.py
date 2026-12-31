"""Light-curve CSV reading (TP-43, SPEC 2.1 ``lightcurve_csv``).

Synthetic rows only. Every invalid file is a ``ValueError`` naming the file,
and the line when there is one.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from varstar_preflight.adapters.lightcurve import LightCurvePoint, read_lightcurve_csv

HEADER = "time_mjd_utc,mag,mag_err\n"


def write(tmp_path: Path, text: str | bytes, name: str = "lc.csv") -> Path:
    path = tmp_path / name
    if isinstance(text, bytes):
        path.write_bytes(text)
    else:
        path.write_bytes(text.encode("utf-8"))
    return path


def test_rows_in_file_order(tmp_path: Path) -> None:
    path = write(tmp_path, HEADER + "61000.5,12.31,0.02\n60999.25,12.47,0.03\n")
    assert read_lightcurve_csv(path) == (
        LightCurvePoint(61000.5, 12.31, 0.02),
        LightCurvePoint(60999.25, 12.47, 0.03),
    )


def test_mag_err_is_optional_and_may_be_blank(tmp_path: Path) -> None:
    without = write(tmp_path, "time_mjd_utc,mag\n61000.5,12.3\n", "a.csv")
    assert read_lightcurve_csv(without) == (LightCurvePoint(61000.5, 12.3, None),)
    blank = write(tmp_path, HEADER + "61000.5,12.3,\n", "b.csv")
    assert read_lightcurve_csv(blank)[0].mag_err is None


def test_tolerated_layout(tmp_path: Path) -> None:
    """BOM, CRLF, spaces, column order, comments, blank lines, other columns."""
    text = (
        "\ufeff# exported from a synthetic pipeline\r\n"
        "\r\n"
        " mag , filter , time_mjd_utc \r\n"
        " 12.5 , V , 61000.125 \r\n"
        "# a comment between rows\r\n"
        "12.75,V,61000.25\r\n"
        "\r\n"
    )
    assert read_lightcurve_csv(write(tmp_path, text)) == (
        LightCurvePoint(61000.125, 12.5, None),
        LightCurvePoint(61000.25, 12.75, None),
    )


def test_header_only_is_zero_rows(tmp_path: Path) -> None:
    assert read_lightcurve_csv(write(tmp_path, HEADER)) == ()


def test_negative_magnitudes_are_allowed(tmp_path: Path) -> None:
    path = write(tmp_path, HEADER + "61000.5,-1.2,0.01\n")
    assert read_lightcurve_csv(path)[0].mag == -1.2


@pytest.mark.parametrize(
    "column",
    [
        "time_bjd_tdb",
        "time_hjd_utc",
        "hjd",
        "BJD",
        "jd",
        "mjd",
        "MJD_UTC",
        "time",
        "date_obs",
        "epoch",
        "t",
        "TIME_MJD_UTC",
    ],
)
def test_other_time_columns_are_refused(tmp_path: Path, column: str) -> None:
    path = write(tmp_path, f"time_mjd_utc,mag,{column}\n61000.5,12.3,1.0\n")
    with pytest.raises(ValueError, match=f"'{column}' looks like a time column"):
        read_lightcurve_csv(path)


def test_a_time_column_instead_of_mjd_names_the_conversion(tmp_path: Path) -> None:
    path = write(tmp_path, "time_bjd_tdb,mag\n2461000.5,12.3\n")
    with pytest.raises(ValueError, match="does not convert time scales"):
        read_lightcurve_csv(path)


@pytest.mark.parametrize("column", ["type", "magnitude", "flux", "telescope"])
def test_columns_that_only_start_like_times_are_ignored(
    tmp_path: Path, column: str
) -> None:
    path = write(tmp_path, f"time_mjd_utc,mag,{column}\n61000.5,12.3,x\n")
    assert len(read_lightcurve_csv(path)) == 1


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("", "no header row"),
        ("# only a comment\n", "no header row"),
        ("time_mjd_utc,mag_err\n61000.5,0.1\n", "missing column.*mag"),
        ("mag\n12.3\n", "missing column.*time_mjd_utc"),
        ("time_mjd_utc,mag,mag\n61000.5,1,2\n", "'mag' appears twice"),
        ("time_mjd_utc,mag,\n61000.5,1,2\n", "has no name"),
        (HEADER + "61000.5,12.3\n", "line 2: 2 field"),
        (HEADER + "61000.5,12.3,0.1,9\n", "line 2: 4 field"),
        (HEADER + "61000.5,NaN,0.1\n", "line 2: mag is 'NaN'"),
        (HEADER + "nan,12.3,0.1\n", "time_mjd_utc is 'nan'"),
        (HEADER + "61000.5,12.3,inf\n", "mag_err is 'inf'"),
        (HEADER + "61000.5,-inf,0.1\n", "mag is '-inf'"),
        (HEADER + "61000.5,bright,0.1\n", "'bright' is not a number"),
        (HEADER + ",12.3,0.1\n", "time_mjd_utc is empty"),
        (HEADER + "61000.5,,0.1\n", "mag is empty"),
        (HEADER + "61000.5,12.3,-0.1\n", "mag_err -0.1 is negative"),
        (HEADER + "2461000.5,12.3,0.1\n", "is a Julian Date, not an MJD"),
        (HEADER + "1325.3,12.3,0.1\n", "line 2: time_mjd_utc 1325.3 is too small"),
        (HEADER + "61000.5,12.3,0.1\n\n# c\n61000.6,12.4\n", "line 5: 2 field"),
    ],
)
def test_invalid_files_are_refused(tmp_path: Path, text: str, message: str) -> None:
    path = write(tmp_path, text)
    with pytest.raises(ValueError, match=message) as error:
        read_lightcurve_csv(path)
    assert str(path) in str(error.value)


def test_not_utf8_is_refused(tmp_path: Path) -> None:
    path = write(tmp_path, HEADER.encode() + b"61000.5,12.3,0.1 \xb1\n")
    with pytest.raises(ValueError, match="not UTF-8"):
        read_lightcurve_csv(path)


def test_missing_file_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="cannot be read"):
        read_lightcurve_csv(tmp_path / "absent.csv")


def test_a_directory_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="cannot be read"):
        read_lightcurve_csv(tmp_path)
