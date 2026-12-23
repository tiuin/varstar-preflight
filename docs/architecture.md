# Architecture

A one-screen map of the code for a developer new to the repository.

Read the [user guide](guide.md) first for the concepts (audit, input, target, check, finding, report, requirements profile). One audit flows through the package like this:

```text
cli ──► api.audit() ──► adapters ──► Gaia, VizieR (VSX, variable catalogs), SkyBoT  (--online only)
 │        │   ▲            └──► cache on disk, service limits
 │        │   └── typed results (CatalogResult or Unavailable)
 │        ├──► checks: pure functions, typed data in, Finding out
 │        └──► AuditReport (models)
 └──► report: terminal summary;  AuditReport.to_json(): the JSON report
```

| Module (`src/varstar_preflight/`) | Owns |
| --- | --- |
| `models.py` | The data types: `AuditInput` (validated input), `Finding`, `AuditReport`, catalog rows, severities. Frozen Pydantic models that enforce SPEC rules at construction, so an invalid report cannot exist. |
| `config.py` | Thresholds and service settings (`default_config.toml`, `--config` overrides, `config_hash`) and loading requirements profiles (`profiles/*.toml`). |
| `api.py` | The orchestrator, and the only module that calls adapters. `_run` reads top to bottom: light curve, target, the seven findings, the report. Start reading here. |
| `adapters/` | All I/O. `gaia.py`, `vsx.py`, `known_variables.py` and `skybot.py` build queries and parse answers (`vizier.py` holds what the VizieR-served ones share: the endpoint, the answering-host line and the table-block reader); `cache.py` holds the disk cache and the offline and expiry rules; `http_client.py` is the polite client (retries, backoff, mirrors, allowed hosts); `service_guard.py` holds the request limits shared across processes, per service (VSX and the variable catalogs are both VizieR); `services.py` wires them together; `lightcurve.py` reads the user's CSV. |
| `checks/` | One module per check, plus `target.py` (finding the Gaia target) and `astrometry.py` (proper-motion propagation). No I/O and no network: given the same data, a check always returns the same finding. |
| `provenance.py` | Tool version, the clock, canonical query parameters, and citations (`citations.toml`). |
| `report.py`, `cli.py` | Terminal text, and the command line: argument parsing, exit codes, the `--online` terms notice. |

Three rules keep this shape. [AGENTS.md](../AGENTS.md) has them all, and `tests/unit/test_module_boundaries.py` enforces them:
- `checks` never import `adapters`.
- `models` and `config` import no other package module.
- Only `cli` prints.

Tests mirror the layers:
- `tests/unit/`: mostly one file per module.
- `tests/golden/`: whole audits replayed against synthetic catalog answers, with byte-exact frozen reports.
- `tests/real/`: local-only replays of real stars.
- Shared fakes: `tests/fakes.py`.

[TESTING.md](../TESTING.md) explains each layer.
