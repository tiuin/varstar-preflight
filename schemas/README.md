# Schemas

This folder holds [JSON Schemas](https://json-schema.org/) (draft 2020-12): machine-readable descriptions of the data formats varstar-preflight reads and writes. Other programs can use them to check that a file is valid, in any language, without importing varstar-preflight. They are generated from the Python models, so they always match the code.

The formats describe an audit's **input**, its **report**, and a **requirements profile**; the [user guide](../docs/guide.md#concepts) explains these terms.

## The three formats

| Folder | Describes | Version field |
| --- | --- | --- |
| `varstar-preflight-input` | A validated input. | shared with the report |
| `varstar-preflight-report` | A report as JSON (`--json report.json`, or `report.to_json()` in Python). The input is inside it, as `input_summary.input`. | `schema_version` |
| `varstar-preflight-profile` | The file format of a requirements profile: which keys a profile TOML file may have. | `format_version` |

Input and report share one version number, because the report contains the input.

A profile has two kinds of version, which are easy to confuse:
- `format_version` versions the file format, which is what this schema describes.
- The dated `id` versions the content, which is the reading of the VSX guidelines.

A changed reading is a new profile file with a new `id`. Only a change to the format itself needs a new schema.

[SPEC.md](../SPEC.md) §2.1 (input), §3 (checks), §4 (report) and §3.2 #5 (profile) give the full rules.

## Layout and versions

```text
schemas/<format>/<MAJOR.MINOR.PATCH>.schema.json
```

- **Semantic versioning:** a change that makes valid data invalid is major, an addition is minor, and a patch only changes descriptions.
- **One file per version.** Released files never change; older versions stay so that older reports can still be validated.
- **Published URL:** each schema's `$id` is its file on GitHub, `https://raw.githubusercontent.com/tiuin/varstar-preflight/main/schemas/<format>/<version>.schema.json`. A report has no `$schema` key; its `schema_version` names the report schema at that address.

## Changing a schema

Never edit these files by hand. They are generated from the Pydantic models: `AuditInput` and `AuditReport` in `src/varstar_preflight/models.py`, and `RequirementsProfile` in `src/varstar_preflight/config.py`. After changing a model:

1. Bump its version (`SCHEMA_VERSION` or `PROFILE_FORMAT_VERSION`).
2. Regenerate the schemas:

   ```bash
   .venv/bin/python -m tests.tools.write_schemas
   ```

3. Pin the new file's SHA-256 in `tests/unit/test_schemas.py`.

The tests fail if a schema no longer matches its model, or if a pinned file changes.
