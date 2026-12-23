"""Record live responses for a real-object reference case (TP-41, TESTING 5).

Usage (sends real queries; run it on purpose, never from CI)::

    VARSTAR_PREFLIGHT_REAL_DATA_DIR=/path/outside/the/repo \\
        .venv/bin/python -m tests.tools.record_fixture tests/real/cases/<id>.yaml

The note must already hold ``id``, ``description``, ``object`` and ``input``
(``audit()`` keyword names). The tool runs one online audit through the real
adapters, so the configured mirrors, retry policy and shared service limits
apply exactly as for a user, and:

* writes every response body, a ``manifest.json`` and the full report into
  ``$VARSTAR_PREFLIGHT_REAL_DATA_DIR/<id>/``, which must lie outside the
  repository: real data is never committed (AGENTS.md, Data Licensing);
* fills the note's ``sources`` with the query URL, retrieval time, release
  and SHA-256 of each response, keeping everything else in the note
  (``expected`` is the maintainer's to write, after reading the report).

Only response bodies are stored: no request or response headers, and the
query URLs carry nothing but the query. Responses are keyed by their exact
cache key, so a source queried twice (e.g. a second Gaia cone for the
neighbors) is replayed faithfully.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import urllib.parse
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from varstar_preflight import audit
from varstar_preflight.adapters.cache import CacheEntry, CacheKey, DiskCache
from varstar_preflight.adapters.cache_dir import default_cache_dir
from varstar_preflight.adapters.http_client import (
    HttpRequest,
    HttpResponse,
    Transport,
    UrllibTransport,
    system_monotonic,
    system_sleep,
)
from varstar_preflight.adapters.services import CatalogServices
from varstar_preflight.config import KNOWN_HOSTS, load_config
from varstar_preflight.models import AuditReport, Source
from varstar_preflight.provenance import system_now

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR_ENV = "VARSTAR_PREFLIGHT_REAL_DATA_DIR"
NOTE_KEYS = ("id", "description", "object", "input")
SUFFIX = {
    Source.GAIA: "csv",
    Source.VSX: "tsv",
    Source.KNOWN_VARIABLES: "tsv",
    Source.SKYBOT: "txt",
}
ALL_HOSTS = frozenset(host for hosts in KNOWN_HOSTS.values() for host in hosts)


def suffix(source: Source, payload: str) -> str:
    """File suffix: Gaia answers are CSV from TAP, tab-separated from VizieR."""
    if source is Source.GAIA and payload.lstrip().startswith("#"):
        return "tsv"
    return SUFFIX[source]


@dataclass(frozen=True)
class Recorded:
    key: CacheKey
    entry: CacheEntry
    query_url: str


def query_url(request: HttpRequest) -> str:
    """The request as one URL (a POST's form body shown as its query string)."""
    encoded = urllib.parse.urlencode(request.params)
    return f"{request.url}?{encoded}" if encoded else request.url


class RecordingTransport:
    """Passes requests on, remembering each host's last successful URL.

    A response is cached as soon as it is fetched, with the host it came
    from, so that host's last successful URL is the one it was fetched by.
    """

    def __init__(self, inner: Transport) -> None:
        self._inner = inner
        self.last_ok: dict[str, str] = {}

    def __call__(
        self, request: HttpRequest, headers: Mapping[str, str], timeout_s: float
    ) -> HttpResponse:
        response = self._inner(request, headers, timeout_s)
        host = urllib.parse.urlsplit(request.url).hostname or ""
        if 200 <= response.status < 300 and host in ALL_HOSTS:
            self.last_ok[host] = query_url(request)
        return response


class RecordingCache(DiskCache):
    """Never answers from disk, so every query is fetched; keeps each write."""

    def __init__(self, transport: RecordingTransport) -> None:
        super().__init__(Path("unused"))
        self._transport = transport
        self.recorded: list[Recorded] = []

    def read(self, key: CacheKey) -> CacheEntry | None:
        return None

    def write(self, key: CacheKey, entry: CacheEntry) -> None:
        url = None if entry.host is None else self._transport.last_ok.get(entry.host)
        if url is None:
            raise AssertionError(f"a {key.source} response with no request seen")
        self.recorded.append(Recorded(key, entry, url))


def data_dir(environ: Mapping[str, str], case_id: str) -> Path:
    value = environ.get(DATA_DIR_ENV)
    if not value:
        raise ValueError(f"set {DATA_DIR_ENV} to a directory outside the repository")
    base = Path(value).resolve()
    if base == ROOT or ROOT in base.parents:
        raise ValueError(f"{DATA_DIR_ENV} must lie outside the repository: {base}")
    return base / case_id


def load_note(path: Path) -> dict[str, Any]:
    note = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(note, dict):
        raise ValueError(f"{path}: not a YAML mapping")
    missing = [key for key in NOTE_KEYS if key not in note]
    if missing:
        raise ValueError(f"{path}: missing {', '.join(missing)}")
    if note["id"] != path.stem:
        raise ValueError(f"{path}: id {note['id']!r} must equal the file name")
    note["description"] = " ".join(str(note["description"]).split())
    if "lightcurve_csv" in note["input"]:
        raise ValueError(f"{path}: light curves are not recorded; drop lightcurve_csv")
    return note


def releases(report: AuditReport) -> dict[Source, str]:
    """The release each source's fetched data came from, per the report."""
    found: dict[Source, str] = {}
    for finding in report.findings:
        for record in finding.provenance.sources:
            found.setdefault(record.source, record.release_or_snapshot)
    return found


def record(
    note_path: Path,
    environ: Mapping[str, str],
    transport: Transport,
    *,
    guard_dir: Path | None,
) -> AuditReport:
    """Run the live audit for ``note_path`` and write data and note."""
    note = load_note(note_path)
    out = data_dir(environ, note["id"])
    config = load_config(note["input"].get("config"))
    recording = RecordingTransport(transport)
    cache = RecordingCache(recording)
    services = CatalogServices.build(
        config,
        cache,
        recording,
        clock=system_monotonic,
        sleep=system_sleep,
        now=system_now,
        guard_dir=guard_dir,
    )
    inputs = {**note["input"], "offline": False}
    report = audit(**inputs, services=services)

    out.mkdir(parents=True, exist_ok=True)
    release = releases(report)
    responses: list[dict[str, Any]] = []
    counts: dict[Source, int] = {}
    for item in cache.recorded:
        counts[item.key.source] = counts.get(item.key.source, 0) + 1
        name = f"{item.key.source.value}_{counts[item.key.source]}"
        name += f".{suffix(item.key.source, item.entry.payload)}"
        body = item.entry.payload.encode("utf-8")
        (out / name).write_bytes(body)
        responses.append(
            {
                "source": item.key.source.value,
                "release_or_snapshot": release.get(item.key.source, item.key.release),
                "query_url": item.query_url,
                "retrieved_at_utc": item.entry.fetched_at_utc.strftime(
                    "%Y-%m-%dT%H:%M:%SZ"
                ),
                "sha256": hashlib.sha256(body).hexdigest(),
                "file": name,
                "host": item.entry.host,
                "key": item.key.as_json(),
            }
        )
    manifest = {"synthetic": False, "id": note["id"], "responses": responses}
    (out / "manifest.json").write_text(
        json.dumps(manifest, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    (out / "report.json").write_text(report.to_json(), encoding="utf-8", newline="\n")

    note["sources"] = [
        {key: response[key] for key in ("source", "release_or_snapshot", "query_url")}
        | {key: response[key] for key in ("retrieved_at_utc", "sha256", "file")}
        for response in responses
    ]
    ordered = {key: note[key] for key in (*NOTE_KEYS[:3], "sources", "input")}
    ordered |= {key: value for key, value in note.items() if key not in ordered}
    note_path.write_text(
        yaml.safe_dump(ordered, sort_keys=False, allow_unicode=True, width=88),
        encoding="utf-8",
        newline="\n",
    )
    return report


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m tests.tools.record_fixture",
        description="Record live responses for a real-object reference note.",
    )
    parser.add_argument("note", type=Path, help="tests/real/cases/<id>.yaml")
    args = parser.parse_args(argv)
    report = record(
        args.note,
        os.environ,
        UrllibTransport(),
        guard_dir=default_cache_dir(),  # the limits shared with normal use
    )
    sys.stdout.write(
        f"recorded {args.note}: overall {report.overall_severity}\n"
        + "".join(
            f"  {finding.check_id}: {finding.severity}\n" for finding in report.findings
        )
        + "Write `expected` and `expected_overall` into the note from report.json.\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
