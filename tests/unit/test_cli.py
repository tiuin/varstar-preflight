"""The ``varstar-preflight`` command (TP-04): flags, outputs, exit codes, logging."""

from __future__ import annotations

import logging
import subprocess
import sys
from pathlib import Path

import pytest

from tests.fakes import default_findings, finding, report
from varstar_preflight import cli as cli_module
from varstar_preflight.api import data_terms
from varstar_preflight.cli import (
    EXIT_FAIL,
    EXIT_INTERNAL_ERROR,
    EXIT_INVALID_INPUT,
    EXIT_MANUAL_REVIEW,
    EXIT_OK,
    _join_signed_values,
    build_parser,
    exit_code,
    main,
)
from varstar_preflight.models import (
    DISCLAIMER,
    AuditInput,
    AuditReport,
    CheckId,
    ReasonCode,
    Severity,
)

OFFLINE = ["--ra", "123.456", "--dec", "-45.678", "--offline"]


def run(capsys: pytest.CaptureFixture[str], *args: str) -> tuple[int, str, str]:
    code = main([*OFFLINE, *args])
    out, err = capsys.readouterr()
    return code, out, err


# --- Exit codes -------------------------------------------------------------------


def report_with(severity: Severity) -> AuditReport:
    """A valid report whose worst finding (COMPLETENESS) has ``severity``."""
    findings = default_findings()
    for check in (CheckId.PERIOD_ALIAS, CheckId.SSO_SKYBOT):
        findings[check] = finding(check)
    findings[CheckId.COMPLETENESS] = finding(
        CheckId.COMPLETENESS,
        severity,
        reason=None if severity is Severity.PASS else "test",
        reason_code=(
            ReasonCode.INPUT_MISSING if severity is Severity.NOT_CHECKED else None
        ),
    )
    return report(findings=tuple(findings.values()), overall_severity=severity)


@pytest.mark.parametrize(
    ("severity", "code"),
    [
        (Severity.PASS, EXIT_OK),
        (Severity.WARN, EXIT_OK),
        (Severity.NOT_CHECKED, EXIT_OK),
        (Severity.MANUAL_REVIEW, EXIT_MANUAL_REVIEW),
        (Severity.FAIL, EXIT_FAIL),
    ],
)
def test_exit_code_follows_overall_severity(severity: Severity, code: int) -> None:
    assert exit_code(report_with(severity)) == code


def test_exit_code_values_are_the_spec_contract() -> None:
    codes = (EXIT_OK, EXIT_FAIL, EXIT_INVALID_INPUT, EXIT_INTERNAL_ERROR)
    assert codes == (0, 1, 2, 3)
    assert EXIT_MANUAL_REVIEW == 4


# --- Runs -----------------------------------------------------------------------


def test_offline_run_prints_summary_and_exits_0(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code, out, err = run(capsys, "--survey", "ZTF")
    assert code == EXIT_OK
    assert "overall WARN" in out
    assert "[OFFLINE_MISS]" in out
    assert "DATA CREDITS" not in out  # nothing was used
    assert " ".join(DISCLAIMER.split()) in " ".join(out.split())
    assert err == ""


def test_full_citations_option_is_passed_to_the_summary(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli_module, "audit", lambda *args, **kwargs: report())
    _, short, _ = run(capsys)
    _, full, _ = run(capsys, "--full-citations")
    assert "DATA CREDITS" in short and "DATA ACKNOWLEDGMENTS" not in short
    assert "DATA ACKNOWLEDGMENTS" in full and "DATA CREDITS" not in full


def test_json_is_written_and_valid(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    path = tmp_path / "report.json"
    code, _, _ = run(capsys, "--period-days", "0.42", "--json", str(path))
    assert code == EXIT_OK
    data = path.read_bytes()
    assert b"\r\n" not in data
    loaded = AuditReport.from_json(data.decode("utf-8"))
    assert loaded.input_summary.provided_fields == ("offline", "period_days")
    assert loaded.to_json().encode("utf-8") == data


def test_unwritable_json_path_is_invalid_input(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    code, out, err = run(capsys, "--json", str(tmp_path / "missing" / "r.json"))
    assert code == EXIT_INVALID_INPUT
    assert "cannot write" in err
    assert out == ""


@pytest.mark.parametrize(
    "args",
    [
        ["--period-days", "nan"],
        ["--period-days", "-1"],
        ["--config", "/nonexistent/varstar_preflight.toml"],
    ],
)
def test_invalid_input_exits_2(
    capsys: pytest.CaptureFixture[str], args: list[str]
) -> None:
    code, out, err = run(capsys, *args)
    assert code == EXIT_INVALID_INPUT
    assert err.startswith("varstar-preflight: error: invalid input: ")
    assert "errors.pydantic.dev" not in err
    assert out == ""


@pytest.mark.parametrize(
    "args",
    [
        ["--survey", "ZTF", "--radius-arcsec", "3"],
        ["--survey", "Kepler"],
        ["--period-days", "short"],
        ["--unknown-flag"],
    ],
)
def test_argument_errors_exit_2(
    capsys: pytest.CaptureFixture[str], args: list[str]
) -> None:
    with pytest.raises(SystemExit) as raised:
        main([*OFFLINE, *args])
    assert raised.value.code == EXIT_INVALID_INPUT


def test_missing_position_exits_2() -> None:
    with pytest.raises(SystemExit) as raised:
        main(["--offline"])
    assert raised.value.code == EXIT_INVALID_INPUT


def test_bad_position_exits_2(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--ra", "25:00:00", "--dec", "0", "--offline"]) == 2
    assert "sexagesimal RA is read as hours" in capsys.readouterr().err


def test_default_run_is_offline(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--ra", "123.456", "--dec", "-45.678"]) == EXIT_OK
    assert "Offline (the default)" in capsys.readouterr().out


def test_online_and_offline_together_are_rejected() -> None:
    with pytest.raises(SystemExit) as exc:
        main(["--ra", "1", "--dec", "1", "--online", "--offline"])
    assert exc.value.code == 2


def test_unexpected_error_exits_3(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*args: object, **kwargs: object) -> AuditReport:
        raise KeyError("bug")

    monkeypatch.setattr("varstar_preflight.cli.audit", broken)
    code, out, err = run(capsys)
    assert code == EXIT_INTERNAL_ERROR
    assert "internal error" in err
    assert "KeyError" in err  # traceback, for the bug report
    assert out == ""


# --- Argument handling ------------------------------------------------------------


@pytest.mark.parametrize(
    ("argv", "expected"),
    [
        (["--dec", "-45:40:40.8"], ["--dec=-45:40:40.8"]),
        (["--ra", "1", "--dec", "-.5"], ["--ra", "1", "--dec=-.5"]),
        (["--dec", "-45.6"], ["--dec=-45.6"]),
        (["--dec", "--offline"], ["--dec", "--offline"]),
        (["--period-days", "-1"], ["--period-days", "-1"]),
        (["--dec"], ["--dec"]),
    ],
)
def test_join_signed_values(argv: list[str], expected: list[str]) -> None:
    assert _join_signed_values(argv) == expected


def test_southern_sexagesimal_dec(capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["--ra", "08:13:49.44", "--dec", "-45:40:40.8", "--offline"])
    assert code == EXIT_OK
    assert "Dec -45:40:40.8" in capsys.readouterr().out


def test_flags_are_kebab_case_of_audit_fields() -> None:
    expected = {
        "--" + name.replace("_", "-")
        for name in AuditInput.model_fields
        if name != "position"
    } | {"--ra", "--dec"}
    options = {
        option for action in build_parser()._actions for option in action.option_strings
    }
    assert expected <= options


# --- Logging ------------------------------------------------------------------------


def test_verbose_sets_package_log_level(capsys: pytest.CaptureFixture[str]) -> None:
    run(capsys, "-vv")
    assert logging.getLogger("varstar_preflight").level == logging.DEBUG
    run(capsys)
    assert logging.getLogger("varstar_preflight").level == logging.WARNING
    handlers = [
        h
        for h in logging.getLogger("varstar_preflight").handlers
        if h.get_name() == "varstar_preflight.cli"
    ]
    assert len(handlers) == 1  # repeated runs do not stack handlers


# --- Entry points ---------------------------------------------------------------------


def test_python_dash_m_runs_the_cli() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "varstar_preflight", *OFFLINE],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == EXIT_OK, result.stderr
    assert "overall" in result.stdout


# --- Network opt-in per run ------------------------------------------------------

POSITION = ["--ra", "123.456", "--dec", "-45.678"]


class AuditSpy:
    """Stands in for ``audit`` behind the CLI and records the ``offline`` it got."""

    def __init__(self) -> None:
        self.offline: list[object] = []

    def __call__(self, ra: str, dec: str, **fields: object) -> AuditReport:
        self.offline.append(fields["offline"])
        offline = fields["offline"] is not False
        return report(
            offline_mode=offline,
            input_summary=report().input_summary.model_copy(
                update={
                    "input": AuditInput.from_user(123.456, -45.678, offline=offline)
                }
            ),
        )


@pytest.fixture
def spy(monkeypatch: pytest.MonkeyPatch) -> AuditSpy:
    audit_spy = AuditSpy()
    monkeypatch.setattr(cli_module, "audit", audit_spy)
    return audit_spy


@pytest.mark.parametrize(
    ("flags", "offline", "shown"),
    [(["--online"], False, True), (["--offline"], True, False), ([], None, False)],
)
def test_data_terms_are_shown_on_every_online_run(
    flags: list[str],
    offline: bool | None,
    shown: bool,
    spy: AuditSpy,
    capsys: pytest.CaptureFixture[str],
) -> None:
    for _ in range(2):  # every run, never remembered
        main([*POSITION, *flags])
        out = " ".join(capsys.readouterr().out.split())
        for name, terms in data_terms().items():
            assert (f"{name}: {terms}" in out) is shown
        assert ("You are responsible for following these terms" in out) is shown
    assert spy.offline == [offline, offline]


def test_data_terms_come_before_the_run(
    spy: AuditSpy, capsys: pytest.CaptureFixture[str]
) -> None:
    main([*POSITION, "--online"])
    out = capsys.readouterr().out
    assert out.index("You are responsible") < out.index("overall")


def test_online_is_not_remembered(spy: AuditSpy) -> None:
    main([*POSITION, "--online"])
    main(POSITION)
    assert spy.offline == [False, None]  # None: audit()'s own default, offline
