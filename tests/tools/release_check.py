"""Release check (TP-03): list what still blocks a first release.

Opt-in and outside normal CI, because it fails by design until the work is
done. Run it before tagging a release::

    .venv/bin/python -m tests.tools.release_check

It fails (exit 1, one line per blocker) while any of these remain:

- a ``**to be confirmed**`` entry in ``DATA_SOURCES.md``;
- a citation in ``citations.toml`` that is not ``verified = true``;
- a draft requirements profile: the default one, or any packaged file.
"""

from __future__ import annotations

import sys
from collections.abc import Iterable, Mapping
from importlib import resources
from pathlib import Path

from varstar_preflight.config import (
    DEFAULT_REQUIREMENTS_PROFILE,
    PROFILES_PACKAGE_DIR,
    load_requirements_profile,
)
from varstar_preflight.models import Source
from varstar_preflight.provenance import Acknowledgment, load_acknowledgments

ROOT = Path(__file__).resolve().parents[2]
DATA_SOURCES = ROOT / "DATA_SOURCES.md"
# The marker DATA_SOURCES.md puts on each entry not yet confirmed from the
# provider's own pages (its introduction names the marker without bold).
MARKER = "**to be confirmed**"


def unconfirmed_entries(text: str) -> list[str]:
    """One blocker per line of ``DATA_SOURCES.md`` that carries the marker."""
    found = []
    for number, line in enumerate(text.splitlines(), start=1):
        if MARKER in line:
            end = line.index(MARKER)
            context = line[max(0, end - 60) : end]
            found.append(f"DATA_SOURCES.md:{number}: ...{context}{MARKER}")
    return found


def unverified_citations(acknowledgments: Mapping[Source, Acknowledgment]) -> list[str]:
    """One blocker per citation not marked ``verified = true``."""
    return [
        f"citations.toml: [{source.value}] is not verified"
        for source, ack in sorted(
            acknowledgments.items(), key=lambda item: item[0].value
        )
        if not ack.verified
    ]


def draft_profiles(
    default_id: str, default_status: str, packaged: Iterable[str]
) -> list[str]:
    """Blockers for a draft default profile and for any packaged draft file."""
    blockers = []
    if default_status == "draft":
        blockers.append(f"default requirements profile {default_id} is a draft")
    blockers.extend(
        f"packaged requirements profile {name} is a draft"
        for name in sorted(packaged)
        if name.endswith("-draft") and name != default_id
    )
    return blockers


def packaged_profile_ids() -> list[str]:
    folder = resources.files("varstar_preflight").joinpath(PROFILES_PACKAGE_DIR)
    return [
        entry.name.removesuffix(".toml")
        for entry in folder.iterdir()
        if entry.name.endswith(".toml")
    ]


def blockers() -> list[str]:
    default = load_requirements_profile(DEFAULT_REQUIREMENTS_PROFILE)
    return [
        *unconfirmed_entries(DATA_SOURCES.read_text(encoding="utf-8")),
        *unverified_citations(load_acknowledgments()),
        *draft_profiles(default.id, default.status, packaged_profile_ids()),
    ]


def main() -> int:
    found = blockers()
    for blocker in found:
        print(blocker)
    if found:
        print(f"release check: {len(found)} blocker(s) (BACKLOG TP-03)")
        return 1
    print("release check: nothing blocks a release")
    return 0


if __name__ == "__main__":
    sys.exit(main())
