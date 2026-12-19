# Contributing to varstar-preflight

varstar-preflight is licensed under Apache-2.0. By contributing, you agree your contribution is your original work (or from an Apache-2.0-compatible source, attributed) and is licensed under Apache-2.0.

## Architecture

Read the [user guide](docs/guide.md) first for the concepts (audit, input, target, check, finding, report, requirements profile). One audit flows through the package like this:

```text
cli ──► api.audit() ──► adapters ──► Gaia, VizieR (VSX), SkyBoT    (network only with --online)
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
| `api.py` | The orchestrator, and the only module that calls adapters. `_run` reads top to bottom: light curve, target, the six findings, the report. Start reading here. |
| `adapters/` | All I/O. `gaia.py`, `vsx.py` and `skybot.py` build queries and parse answers; `cache.py` holds the disk cache and the offline and expiry rules; `http_client.py` is the polite client (retries, backoff, mirrors, allowed hosts); `service_guard.py` holds the request limits shared across processes; `services.py` wires them together; `lightcurve.py` reads the user's CSV. |
| `checks/` | One module per check, plus `target.py` (finding the Gaia target) and `astrometry.py` (proper-motion propagation). No I/O and no network: given the same data, a check always returns the same finding. |
| `provenance.py` | Tool version, the clock, canonical query parameters, and citations (`citations.toml`). |
| `report.py`, `cli.py` | Terminal text, and the command line: argument parsing, exit codes, the `--online` terms notice. |

Three rules keep this shape. [AGENTS.md](AGENTS.md) has them all, and `tests/unit/test_module_boundaries.py` enforces them:
- `checks` never import `adapters`.
- `models` and `config` import no other package module.
- Only `cli` prints.

Tests mirror the layers:
- `tests/unit/`: mostly one file per module.
- `tests/golden/`: whole audits replayed against synthetic catalog answers, with byte-exact frozen reports.
- `tests/real/`: local-only replays of real stars.
- Shared fakes: `tests/fakes.py`.

[TESTING.md](TESTING.md) explains each layer.

## Rules

The engineering, data-licensing, and testing rules live in one place, [AGENTS.md](AGENTS.md), and apply to human and AI contributors alike. The most important:

- **Never commit real catalog or service data** (VSX, Gaia, SkyBoT, VizieR, SIMBAD, ...). Test fixtures are synthetic, with clearly fake identifiers. Real-object checks are stored outside the repository and referenced by URL and checksum ([TESTING.md](TESTING.md) §5).
- **Write original prose.** Don't paste text from provider documentation into code, comments, or messages; link to it.
- **No live network calls in default tests.** Network tests are opt-in (`@pytest.mark.network`).

## Before Opening a Pull Request

- [ ] Behavior matches [SPEC.md](SPEC.md); spec changes are in the same pull request.
- [ ] New rules or parsers have tests with synthetic edge cases.
- [ ] The verification commands in [AGENTS.md](AGENTS.md) pass.
- [ ] The commit message cites its `TP-NN` task from [BACKLOG.md](BACKLOG.md).

## Reporting Issues

- **Bugs:** include a minimal synthetic input that reproduces the problem, with expected vs. actual output.
- **New checks:** describe the VSX requirement in your own words, link the source, and explain which submission error it prevents.
