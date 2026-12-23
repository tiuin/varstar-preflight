"""Terminal text: the ``AuditReport`` summary and the ``--online`` terms notice.

Formatting only. May import only ``varstar_preflight.models``. JSON is
``AuditReport.to_json``.
"""

from __future__ import annotations

import textwrap
from collections.abc import Mapping

from varstar_preflight.models import (
    EXPERIMENTAL_GAIA_RELEASES,
    AuditReport,
    Finding,
    GaiaRelease,
)

WIDTH = 88
DATA_SOURCES_URL = (
    "https://github.com/tiuin/varstar-preflight/blob/main/DATA_SOURCES.md"
)
_SEVERITY_COLUMN = 13  # len("MANUAL_REVIEW")
_INDENT = " " * (2 + _SEVERITY_COLUMN + 1)


# ESA's known-issues page for each experimental Gaia release (TP-09).
GAIA_KNOWN_ISSUES_URL = {
    GaiaRelease.DR4: "https://www.cosmos.esa.int/web/gaia/dr4-known-issues",
}


def format_summary(report: AuditReport) -> str:
    """Plain-text summary for a terminal (SPEC 6), ending with the disclaimer.

    Deterministic: the same report always gives the same text.
    """
    summary = report.input_summary
    position = summary.input.position
    lines = [
        f"varstar-preflight {report.tool_version}: overall {report.overall_severity}",
        f"Position: RA {position.ra_input}, Dec {position.dec_input} "
        f"(ICRS, epoch MJD {summary.input.coord_epoch_mjd_utc} UTC)",
        f"Gaia {summary.input.gaia_release} target: {_target(report)}",
    ]
    if summary.input.gaia_release in EXPERIMENTAL_GAIA_RELEASES:
        lines += _wrap(
            f"Gaia {summary.input.gaia_release} is experimental: ESA is still "
            f"updating it ({GAIA_KNOWN_ISSUES_URL[summary.input.gaia_release]}); "
            "compare with a DR3 run. Source IDs differ between releases.",
            "  ",
        )
    lines.append(_network(report))
    lines.append("")
    for finding in report.findings:
        lines.extend(_finding_lines(finding))
    if report.citations:
        lines += ["", "Data acknowledgments:"]
        for citation in report.citations:
            lines += _wrap(f"{citation.source}: {citation.acknowledgment}", "  ")
            for reference in citation.references:
                lines += _wrap(f"cite: {reference}", "    ")
            lines += _wrap(f"terms: {citation.terms}", "    ")
            lines += _wrap(
                f"text retrieved {citation.retrieved} from: "
                + "; ".join(citation.retrieved_from),
                "    ",
            )
            for credit in citation.via:
                head = f"served via {credit.service}:"
                if credit.acknowledgment is not None:
                    head += f" {credit.acknowledgment}"
                lines += _wrap(head, "    ", subsequent="      ")
                for reference in credit.references:
                    lines += _wrap(f"cite: {reference}", "      ")
                lines += _wrap(
                    f"text retrieved {credit.retrieved} from: "
                    + "; ".join(credit.retrieved_from),
                    "      ",
                )
    lines += ["", *_wrap(report.disclaimer, "")]
    return "\n".join(lines) + "\n"


def format_terms_notice(terms: Mapping[str, str]) -> str:
    """Each source's data terms in brief, shown on every ``--online`` run (SPEC 2.1).

    ``terms`` maps source names to their summary (``api.data_terms()``).
    """
    lines = [
        "--online: data fetched from these services stays under each "
        "provider's terms. In brief:",
    ]
    for name, summary in terms.items():
        lines += _wrap(f"{name}: {summary}", "  ", subsequent="    ")
    lines += _wrap(
        "You are responsible for following these terms. Full terms and their "
        f"sources: {DATA_SOURCES_URL}",
        "",
    )
    return "\n".join(lines) + "\n\n"


def _network(report: AuditReport) -> str:
    """Whether services could be contacted, and which were (SPEC 6, TP-53)."""
    if report.offline_mode:
        return "Offline (the default): cached data only; --online queries services"
    sent: dict[str, int] = {}
    for finding in report.findings:
        for record in finding.provenance.sources:
            if record.attempts:
                name = record.source.value
                sent[name] = max(sent.get(name, 0), record.attempts)
    if not sent:
        return "Online: every answer came from the cache; no service contacted"
    contacted = ", ".join(
        f"{name} ({n} request(s))" for name, n in sorted(sent.items())
    )
    return f"Online: contacted {contacted}"


def _target(report: AuditReport) -> str:
    target = report.input_summary.target
    if target.source_id is None:
        return str(target.status)
    return f"{target.status} (source_id {target.source_id})"


def _finding_lines(finding: Finding) -> list[str]:
    head = f"  {finding.severity:<{_SEVERITY_COLUMN}} {finding.check_id}: "
    lines = _wrap(head + finding.summary, "", subsequent=_INDENT)
    if finding.reason is not None:
        code = f"[{finding.reason_code}] " if finding.reason_code else ""
        lines += _wrap(code + finding.reason, _INDENT)
    return lines


def _wrap(text: str, indent: str, subsequent: str | None = None) -> list[str]:
    return textwrap.wrap(
        text,
        width=WIDTH,
        initial_indent=indent,
        subsequent_indent=indent if subsequent is None else subsequent,
        break_on_hyphens=False,
    )
