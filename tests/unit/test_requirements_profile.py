"""Packaged requirements profiles (TP-50, SPEC 3.2 #5)."""

from __future__ import annotations

import hashlib
import json
from importlib import resources
from typing import Any

import pytest

from varstar_preflight.checks.completeness import missing_fields, validate_profile
from varstar_preflight.config import (
    DEFAULT_REQUIREMENTS_PROFILE,
    PROFILE_FORMAT_VERSION,
    RequirementsProfile,
    load_requirements_profile,
)
from varstar_preflight.models import AuditInput

PROFILES = resources.files("varstar_preflight").joinpath("profiles")

# SHA-256 of every reviewed (released) profile. Released profiles never
# change: a new reading of the guidelines is a new file and a new entry.
RELEASED_PROFILE_SHA256: dict[str, str] = {
    "requirements-2026-12-19": (
        "df554b1d30e1765f85fcefae07ad07d28ce873e032a249299cbfa77c41e59ef5"
    ),
}


def profile_ids() -> list[str]:
    return sorted(
        entry.name.removesuffix(".toml")
        for entry in PROFILES.iterdir()
        if entry.name.endswith(".toml")
    )


def make_profile(**changes: Any) -> RequirementsProfile:
    data = {
        "format_version": PROFILE_FORMAT_VERSION,
        "id": "test-profile-draft",
        "status": "draft",
        "sources": [
            {"name": "x", "url": "https://example.invalid", "checked": "2026-12-19"}
        ],
        "requires": [{"fields": ["variability_type"], "ref": "V"}],
        "unchecked": [],
        **changes,
    }
    return RequirementsProfile.model_validate_json(json.dumps(data))


def test_default_profile_is_packaged() -> None:
    assert DEFAULT_REQUIREMENTS_PROFILE in profile_ids()


def test_profile_format_version_matches_the_model() -> None:
    assert load_requirements_profile().format_version == PROFILE_FORMAT_VERSION


@pytest.mark.parametrize("profile_id", profile_ids())
def test_every_packaged_profile_loads_and_names_known_fields(profile_id: str) -> None:
    profile = load_requirements_profile(profile_id)
    assert profile.id == profile_id
    validate_profile(profile)


@pytest.mark.parametrize("profile_id", profile_ids())
def test_reviewed_profiles_are_pinned(profile_id: str) -> None:
    profile = load_requirements_profile(profile_id)
    if profile.status == "draft":
        assert profile_id not in RELEASED_PROFILE_SHA256
        return
    digest = hashlib.sha256(
        PROFILES.joinpath(f"{profile_id}.toml").read_bytes()
    ).hexdigest()
    assert RELEASED_PROFILE_SHA256.get(profile_id) == digest, (
        f"{profile_id} is released: never edit it, add a new profile instead"
    )


def test_unknown_profile_is_rejected() -> None:
    with pytest.raises(ValueError, match="no packaged"):
        load_requirements_profile("requirements-1999-01-01")


@pytest.mark.parametrize(
    "changes",
    [
        {"id": "test-profile"},  # draft status, but id lacks -draft
        {"status": "reviewed"},  # reviewed, but id ends in -draft
        {"requires": []},
        {"requires": [{"fields": [], "ref": "V"}]},
        {
            "requires": [
                {
                    "fields": ["period_days"],
                    "ref": "V",
                    "when_variability_kind": "periodic",
                    "when_given": "survey",
                }
            ]
        },
        {"requires": [{"fields": ["period_days"], "ref": "V", "when_kind": "x"}]},
        {"sources": [{"name": "x", "url": "http://insecure", "checked": "2026-12-19"}]},
    ],
)
def test_invalid_profiles_are_rejected(changes: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        make_profile(**changes)


@pytest.mark.parametrize(
    "rule",
    [
        {"fields": ["no_such_field"], "ref": "V"},
        {"fields": ["period_days"], "ref": "V", "when_given": "no_such_field"},
    ],
)
def test_unknown_field_names_are_rejected(rule: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match="unknown fields"):
        validate_profile(make_profile(requires=[rule]))


def test_rules_come_from_the_profile() -> None:
    """A different profile changes what COMPLETENESS requires, with no code change."""
    stricter = make_profile(
        requires=[
            {"fields": ["variability_type"], "ref": "V"},
            {
                "fields": ["peak_epoch_mjd_utc"],
                "ref": "test",
                "when_variability_kind": "aperiodic",
            },
        ]
    )
    flare = AuditInput.from_user(
        10.0, 20.0, variability_type="UV", variability_kind="aperiodic"
    )
    assert missing_fields(flare, stricter) == ("peak_epoch_mjd_utc",)
    assert missing_fields(flare, load_requirements_profile()) == ("magnitude_range",)


SURVEY_REFS = {
    "survey": "ZTF",
    "source": "https://example.invalid/ztf",
    "checked": "2026-12-19",
    "cite": [{"label": "paper", "any_of": ["2019PASP..131a8002B"]}],
}


def test_survey_references_are_looked_up_by_survey() -> None:
    profile = make_profile(survey_references=[SURVEY_REFS])
    entry = profile.references_for("ZTF")
    assert entry is not None
    assert entry.cite[0].any_of == ("2019PASP..131a8002B",)
    assert profile.references_for("TESS") is None


@pytest.mark.parametrize(
    "survey_references",
    [
        [SURVEY_REFS, SURVEY_REFS],  # one entry per survey
        [{**SURVEY_REFS, "source": "http://insecure"}],
        [{**SURVEY_REFS, "cite": []}],
        [{**SURVEY_REFS, "cite": [{"label": "paper", "any_of": []}]}],
    ],
)
def test_invalid_survey_references_are_rejected(
    survey_references: list[dict[str, Any]],
) -> None:
    with pytest.raises(ValueError):
        make_profile(survey_references=survey_references)


def test_unknown_survey_is_rejected() -> None:
    profile = make_profile(survey_references=[{**SURVEY_REFS, "survey": "NOPE"}])
    with pytest.raises(ValueError, match="unknown survey"):
        validate_profile(profile)
