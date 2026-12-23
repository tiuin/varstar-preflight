"""The opt-in release check (TP-03) finds each kind of blocker."""

from __future__ import annotations

from tests.tools import release_check
from varstar_preflight.models import Source
from varstar_preflight.provenance import Acknowledgment


def _ack(*, verified: bool) -> Acknowledgment:
    return Acknowledgment(
        verified=verified,
        acknowledgment="Thanks.",
        terms="Open.",
        retrieved="2026-12-23",
        retrieved_from=("https://example.org/terms",),
    )


def test_marked_entries_block_and_the_plain_phrase_does_not() -> None:
    text = (
        "Intro: unconfirmed entries carry the marker `to be confirmed`.\n"
        "- **DR4:** to be confirmed when DR4 is enabled.\n"
        "- Citation sentences are **to be confirmed**: page down.\n"
    )
    assert release_check.unconfirmed_entries(text) == [
        "DATA_SOURCES.md:3: ...- Citation sentences are **to be confirmed**"
    ]


def test_unverified_citations_block() -> None:
    acks = {Source.VSX: _ack(verified=False), Source.GAIA: _ack(verified=True)}
    assert release_check.unverified_citations(acks) == [
        "citations.toml: [vsx] is not verified"
    ]


def test_draft_profiles_block() -> None:
    assert release_check.draft_profiles(
        "requirements-x-draft", "draft", ["requirements-x-draft", "requirements-w"]
    ) == ["default requirements profile requirements-x-draft is a draft"]
    assert release_check.draft_profiles(
        "requirements-y", "reviewed", ["requirements-y", "requirements-x-draft"]
    ) == ["packaged requirements profile requirements-x-draft is a draft"]
    assert (
        release_check.draft_profiles("requirements-y", "reviewed", ["requirements-y"])
        == []
    )


def test_main_fails_exactly_when_something_blocks() -> None:
    # Reads the real repository files; passes whether or not it is release-ready.
    assert release_check.main() == (1 if release_check.blockers() else 0)
