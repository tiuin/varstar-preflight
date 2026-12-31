"""Terminal text: the ``AuditReport`` summary and the ``--online`` terms notice.

Formatting only. May import only ``varstar_preflight.models``. JSON is
``AuditReport.to_json``.
"""

from __future__ import annotations

import textwrap
from collections.abc import Mapping, Sequence

from varstar_preflight.models import (
    EXPERIMENTAL_GAIA_RELEASES,
    AuditReport,
    Citation,
    Finding,
    GaiaRelease,
    Source,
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


# Headings in the acknowledgments; the source's report name follows each.
SOURCE_TITLES = {
    Source.GAIA: "Gaia",
    Source.KNOWN_VARIABLES: "Known-variable catalogs",
    Source.SKYBOT: "SkyBoT",
    Source.VSX: "VSX",
}

# The short credits: who made each source's data and which service sent it. The
# terms are not repeated here: they come from ``citations`` (DATA_SOURCES.md).
SHORT_CREDITS = {
    Source.GAIA: "ESA/Gaia/DPAC, via {service}",
    Source.KNOWN_VARIABLES: "Gaia, ZTF, ATLAS and ASAS-SN, via CDS/VizieR",
    Source.SKYBOT: "LTE/IMCCE, Paris Observatory",
    Source.VSX: "AAVSO, via CDS/VizieR",
}
_SERVICE_NAMES = {"vizier": "CDS/VizieR", "irsa": "NASA/IPAC IRSA"}


def format_summary(report: AuditReport, *, full_citations: bool = False) -> str:
    """Plain-text summary for a terminal (SPEC 6), ending with the disclaimer.

    ``full_citations`` prints every acknowledgment and reference in place of
    the short credits. Deterministic: the same report always gives the same text.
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
        credits = (
            _citation_lines(report.citations)
            if full_citations
            else _short_credit_lines(report)
        )
        lines += ["", *credits]
    lines += ["", *_title("DISCLAIMER"), *_wrap(report.disclaimer, "")]
    return "\n".join(lines) + "\n"


def _short_credit_lines(report: AuditReport) -> list[str]:
    """One credit per source used, and where the full texts are."""
    lines = _title("DATA CREDITS")
    for citation in report.citations:
        name = SOURCE_TITLES[citation.source]
        if citation.source is Source.GAIA:
            name = f"{name} {report.input_summary.input.gaia_release}"
        served = [_SERVICE_NAMES.get(c.service, c.service) for c in citation.via]
        credit = SHORT_CREDITS[citation.source].format(
            service=" and ".join(served) or "the ESA Gaia archive"
        )
        lines += _wrap(f"{name}: {credit}", "  ", subsequent="    ")
    lines.append("")
    lines += _wrap(
        "Each provider's own terms apply, and some allow only non-commercial use. "
        "If you publish or share these results, the providers ask for full "
        f"acknowledgments and citations. Terms and credits: {DATA_SOURCES_URL} "
        "(or add --full-citations, or see the JSON report from --json)",
        "  ",
    )
    return lines


def _citation_lines(citations: Sequence[Citation]) -> list[str]:
    """What to credit, one headed block per source, each part labelled."""
    lines = _title("DATA ACKNOWLEDGMENTS")
    lines += _wrap("What the data providers ask you to credit if you publish.", "")
    for citation in citations:
        heading = f"{SOURCE_TITLES[citation.source]} ({citation.source})"
        lines += ["", heading, "-" * len(heading)]
        lines += _part("Acknowledgment", [citation.acknowledgment])
        lines += _part("Please cite", citation.references, bullets=True)
        lines += _part("Terms of use, in brief (our summary)", [citation.terms])
        for credit in citation.via:
            served = f"Served via {credit.service}"
            if credit.acknowledgment is not None:
                lines += _part(f"{served}: acknowledgment", [credit.acknowledgment])
            lines += _part(f"{served}: please cite", credit.references, bullets=True)
            lines += _part(
                f"{served}: credits copied on {credit.retrieved} from",
                credit.retrieved_from,
                bullets=True,
            )
        lines += _part(
            f"Credits copied on {citation.retrieved} from",
            citation.retrieved_from,
            bullets=True,
        )
    return lines


def _title(text: str) -> list[str]:
    return [text, "=" * len(text)]


def _part(label: str, texts: Sequence[str], *, bullets: bool = False) -> list[str]:
    """A labelled part of a block, or nothing when there is no text."""
    if not texts:
        return []
    lines = ["", f"  {label}:"]
    for text in texts:
        first = "    - " if bullets else "    "
        lines += _wrap(text, first, subsequent=" " * len(first))
    return lines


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
    """``text`` in lines of ``WIDTH``; a longer word, such as a URL, stays whole."""
    return textwrap.wrap(
        text,
        width=WIDTH,
        initial_indent=indent,
        subsequent_indent=indent if subsequent is None else subsequent,
        break_on_hyphens=False,
        break_long_words=False,
    )
