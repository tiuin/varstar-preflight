"""Generate the committed JSON Schemas in ``schemas/`` (TP-50).

The Pydantic models are the source of truth; these files are generated from
them and checked by ``tests/unit/test_schemas.py``. Layout, one immutable file
per format version (semver, SPEC 4)::

    schemas/varstar-preflight-input/<SCHEMA_VERSION>.schema.json
    schemas/varstar-preflight-report/<SCHEMA_VERSION>.schema.json
    schemas/varstar-preflight-profile/<PROFILE_FORMAT_VERSION>.schema.json

Input and report share one version line (the report embeds the input). After
changing a model, bump its version first, then run::

    .venv/bin/python -m tests.tools.write_schemas
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from varstar_preflight.config import PROFILE_FORMAT_VERSION, RequirementsProfile
from varstar_preflight.models import SCHEMA_VERSION, AuditInput, AuditReport

ROOT = Path(__file__).resolve().parents[2]
SCHEMAS_DIR = ROOT / "schemas"
DIALECT = "https://json-schema.org/draft/2020-12/schema"
# Where each schema is published: its file in the repository (TP-51). Should
# the repository move, later versions get the new address; released files
# keep theirs.
PUBLISHED_AT = "https://raw.githubusercontent.com/tiuin/varstar-preflight/main/schemas/"

INPUT = "varstar-preflight-input"
REPORT = "varstar-preflight-report"
PROFILE = "varstar-preflight-profile"

DESCRIPTIONS = {
    INPUT: (
        "A validated varstar-preflight audit input, as recorded in "
        "input_summary.input of every report. Generated from "
        "varstar_preflight.models.AuditInput; do not edit. Per-field types, "
        "ranges and enums are complete here. Field meanings, sexagesimal "
        "parsing, and rules across fields (one magnitude-range form, "
        "max_mag < min_mag, survey xor radius_arcsec, enabled Gaia releases) "
        "are in SPEC.md section 2."
    ),
    REPORT: (
        "A varstar-preflight report. Generated from "
        "varstar_preflight.models.AuditReport; do not edit. Rules across "
        "fields (one finding per check in order, severity and reason_code "
        "contracts, citations) are in SPEC.md sections 3 and 4."
    ),
    PROFILE: (
        "A varstar-preflight requirements profile (TOML, read through the "
        "JSON data model): varstar-preflight's versioned reading of what a "
        "VSX submission needs. Generated from "
        "varstar_preflight.config.RequirementsProfile; do not edit. Field "
        "names must be audit input names (SPEC.md section 3.2, COMPLETENESS)."
    ),
}


def schema_path(name: str, version: str) -> str:
    """Path below ``schemas/``, e.g. ``varstar-preflight-report/1.0.0.schema.json``."""
    return f"{name}/{version}.schema.json"


def _document(name: str, version: str, schema: dict[str, Any]) -> str:
    document = {
        "$schema": DIALECT,
        "$id": PUBLISHED_AT + schema_path(name, version),
        **schema,
        "title": f"{name} {version}",
        "description": DESCRIPTIONS[name],
    }
    return json.dumps(document, sort_keys=True, indent=2, ensure_ascii=False) + "\n"


def generated() -> dict[str, str]:
    """Path below ``schemas/`` -> exact file content, for the current versions."""
    return {
        schema_path(INPUT, SCHEMA_VERSION): _document(
            INPUT, SCHEMA_VERSION, AuditInput.model_json_schema(mode="validation")
        ),
        schema_path(REPORT, SCHEMA_VERSION): _document(
            REPORT, SCHEMA_VERSION, AuditReport.model_json_schema(mode="serialization")
        ),
        schema_path(PROFILE, PROFILE_FORMAT_VERSION): _document(
            PROFILE,
            PROFILE_FORMAT_VERSION,
            RequirementsProfile.model_json_schema(mode="validation"),
        ),
    }


def main() -> None:
    for relative, text in generated().items():
        path = SCHEMAS_DIR / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
        print(path.relative_to(ROOT))


if __name__ == "__main__":
    main()
