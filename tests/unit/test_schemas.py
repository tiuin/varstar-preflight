"""Committed JSON Schemas match the models and never change (TP-50, SPEC 4).

Regenerate with ``.venv/bin/python -m tests.tools.write_schemas``.
"""

from __future__ import annotations

import hashlib
import json

import pytest

from tests.tools.write_schemas import INPUT, SCHEMAS_DIR, generated, schema_path
from varstar_preflight.models import SCHEMA_VERSION, AuditInput

REGENERATE = "run `.venv/bin/python -m tests.tools.write_schemas`"

# SHA-256 of every schema file ever written, by path below schemas/. Each
# version's file is immutable: a format change bumps its version (SPEC 4),
# which adds a new file and a new entry; existing entries never change.
# Before the first release, unreleased entries may still be updated, saying so
# in the commit message.
PINNED_SHA256 = {
    "varstar-preflight-input/1.0.0.schema.json": (
        "3f6843baaf32c84b4137f4652102fa92c04e969fa3028501a36d6288e74c020f"
    ),
    "varstar-preflight-profile/1.0.0.schema.json": (
        "83aa68a8918dbaa7fb1f5fdf0520179a2553e62213040952e9ad30e8db17af6a"
    ),
    "varstar-preflight-report/1.0.0.schema.json": (
        "441afcf9a6282edb95774209aa574c6e3e064ef229b845b84061a04a077632d3"
    ),
    # 2.0.0: radius_arcsec at most 300 arcsec (TP-52); offline by default (TP-53).
    "varstar-preflight-input/2.0.0.schema.json": (
        "a7f9ee56c2a77f15e7703b423f3870f785b20856f0a8e680d178503438541486"
    ),
    "varstar-preflight-report/2.0.0.schema.json": (
        "5b7cce39c7d9bca4e53e5339491f9b8375121e94244ab87d569c15103518a2e0"
    ),
}


def committed() -> list[str]:
    return sorted(
        path.relative_to(SCHEMAS_DIR).as_posix()
        for path in SCHEMAS_DIR.rglob("*")
        if path.is_file()
    )


def load(relative: str) -> dict[str, object]:
    document: dict[str, object] = json.loads(
        (SCHEMAS_DIR / relative).read_text(encoding="utf-8")
    )
    return document


@pytest.mark.parametrize("relative", sorted(generated()))
def test_current_schemas_match_models(relative: str) -> None:
    path = SCHEMAS_DIR / relative
    assert path.is_file(), f"{relative} is missing: {REGENERATE}"
    assert path.read_text(encoding="utf-8") == generated()[relative], (
        f"{relative} is out of date. If the format changed, bump its version "
        f"first (SPEC 4), then {REGENERATE}"
    )


def test_every_schema_file_is_pinned_and_unchanged() -> None:
    assert committed() == sorted(PINNED_SHA256), (
        "pin every file under schemas/ in PINNED_SHA256"
    )
    for relative, digest in PINNED_SHA256.items():
        actual = hashlib.sha256((SCHEMAS_DIR / relative).read_bytes()).hexdigest()
        assert actual == digest, (
            f"{relative} changed; released schema versions are immutable"
        )


def test_layout_is_name_slash_semver() -> None:
    for relative in committed():
        name, file_name = relative.split("/")
        version = file_name.removesuffix(".schema.json")
        assert name.startswith("varstar-preflight-"), relative
        assert len(version.split(".")) == 3, relative
        assert all(part.isdigit() for part in version.split(".")), relative


def test_schemas_declare_dialect_and_version() -> None:
    for relative in committed():
        document = load(relative)
        assert document["$schema"] == "https://json-schema.org/draft/2020-12/schema"
        name, file_name = relative.split("/")
        assert document["title"] == f"{name} {file_name.removesuffix('.schema.json')}"


def input_properties() -> dict[str, dict[str, list[dict[str, object]]]]:
    properties = load(schema_path(INPUT, SCHEMA_VERSION))["properties"]
    assert isinstance(properties, dict)
    return properties


def test_input_schema_names_every_input_field() -> None:
    assert set(input_properties()) == set(AuditInput.model_fields)


def test_validator_rules_are_declared_in_the_schema() -> None:
    """Rules checked by friendlier validators still appear in the schema."""
    props = input_properties()
    epoch = props["ephemeris_epoch_hjd_utc"]["anyOf"][0]
    assert epoch["minimum"] == 2400000.5
    references = props["references"]["anyOf"][0]
    assert references["minItems"] == 1
    assert references["uniqueItems"] is True
    assert references["items"] == {"pattern": r"\S", "type": "string"}
