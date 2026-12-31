# AGENTS.md

## Source of Truth
- Behavior & contracts: `SPEC.md`
- Testing & fixtures: `TESTING.md`
- Task IDs (TP-NN): `BACKLOG.md`

## Verification Before Handoff
Precedence on conflict: `SPEC.md` > `TESTING.md` > `BACKLOG.md` > `README.md`, `docs/guide.md`. If code, tests, and SPEC disagree, stop and report the conflict; do not pick silently.

## Module Boundaries (Forbidden Imports)
- `varstar_preflight.cli`: may import `varstar_preflight.api`, `varstar_preflight.report`, `varstar_preflight.models`. Forbidden: `varstar_preflight.adapters.*`, `astroquery`, `requests`, `urllib`.
- `varstar_preflight.checks.*`: may import `varstar_preflight.models`, `varstar_preflight.config`, other `varstar_preflight.checks` modules (shared helpers), `astropy.*`. Forbidden: `varstar_preflight.cli`, `varstar_preflight.adapters.*`, network/HTTP clients.
- `varstar_preflight.adapters.*`: owns all external I/O (network, cache, and user files such as `lightcurve_csv`) and cache reads/writes. Forbidden: `varstar_preflight.cli`, `varstar_preflight.checks.*`.
- `varstar_preflight.api`: the only module that calls adapters. Resolves the target, passes typed adapter results into checks. Forbidden: `varstar_preflight.cli`.
- `varstar_preflight.report`: formatting only; may import `varstar_preflight.models`.
- `varstar_preflight` (the package root): re-exports the public API; may import `varstar_preflight.api` only.
- `varstar_preflight.__main__`: `python -m varstar_preflight`; may import `varstar_preflight.cli` only.
- `varstar_preflight.provenance`: tool version, the clock seam (`system_now`, the only wall-clock read), canonical query parameters, citations; may import `varstar_preflight.models`, `varstar_preflight.config`. Used by `api` and adapters.
- `varstar_preflight.models`, `varstar_preflight.config`: leaf modules; import nothing else from `varstar_preflight`.
- Network clients (listed in the boundary test) are forbidden in `cli` and `checks`. Every new module needs a rule in `tests/unit/test_module_boundaries.py`, which also enforces these source rules from the sections below: every `astropy.time.Time` names its `scale`; text I/O uses `encoding="utf-8"`; no `shell=`; only `cli` prints, touches `sys.stdout`/`sys.stderr`, or configures logging; clock reads only at the injected seams.

## Validity: One Source Each (TP-50)
- Per-field input and report rules (types, ranges, enums): the Pydantic models in `varstar_preflight.models`. `schemas/<format>/<version>.schema.json` are generated from them (`.venv/bin/python -m tests.tools.write_schemas`) and drift-tested; never edit them by hand. A format change bumps its version first (`SCHEMA_VERSION` for input and report, `PROFILE_FORMAT_VERSION` for profiles; semver per SPEC §4), adding a new file; every schema file is pinned by SHA-256 in `tests/unit/test_schemas.py`. A rule a custom validator enforces is also declared via `json_schema_extra` from the same constant.
- What a VSX submission needs (`COMPLETENESS`): the packaged requirements profile `src/varstar_preflight/profiles/<id>.toml`, varstar-preflight's own dated reading. Our identifiers say `varstar-preflight`/`requirements`, not `vsx`; "VSX" appears only in prose naming the service. Change the rules there, not in code or SPEC. Reviewed profiles are immutable (new reading -> new file and ID).
- Field meanings and rules across fields: SPEC §2-§4. Never restate a range, enum, or required-field list in another place (prose, comments, code); point to its source.

## Data & Physics Contracts
- Boundary types: validate external inputs in `varstar_preflight.models` (frozen Pydantic v2 models). Reject `NaN`/`inf`, out-of-range RA/Dec, non-positive periods/radii/amplitudes with `ValueError`. Frozen is shallow: collections in models are `tuple`s. `Scalar = float | int | str | bool | None`; `parameters` is `Mapping[str, Scalar]`; `metrics` is `Mapping[str, Scalar | tuple[Scalar, ...] | tuple[Mapping[str, Scalar], ...]]` (SPEC §4: no deeper nesting); no untyped `dict`/`Any` crosses a module boundary. `audit()` takes `ra`/`dec` and everything else keyword-only.
- Units/frames: store angles/separations/epochs as `astropy.units.Quantity` / `astropy.time.Time`, or suffix every bare float with its unit (`*_deg`, `*_arcsec`, `*_mas_yr`, `*_mjd_utc`, `*_bjd_tdb`, `*_days`, `*_mag`; dimensionless `*_ratio`). Never mix raw floats across frames.
- Thresholds: read from loaded config only; no hardcoded PSF radii, alias windows, or contamination cutoffs in `checks/`.
- Scraping: zero `aavso.org` HTML scraping/parsing.
- Read-only (SPEC §1, permanent): never add code that submits, uploads, logs in, or sends anything but catalog queries. The network allowlist is `adapters.http_client.ALLOWED_HOSTS`: query services only, HTTPS only, enforced in `UrllibTransport` (redirects included). Do not widen it without a SPEC change.

## Numeric Invariants
- Build every `astropy.time.Time` with an explicit `scale`. Gaia `ref_epoch` is a Julian year (TCB) read per row, never hardcoded (do not assume DR3's 2016.0 holds for other releases); convert through `Time`, never subtract float years from MJD-UTC.
- Mismatched frames, untagged/naive times, or mixed epochs in a helper raise `ValueError`/`TypeError`; never coerce, average, or "fix up" silently.
- Raw and derived values are separate fields (input/catalog position vs propagated position); never overwrite either.
- Invalid vs missing: user-supplied `NaN`/`inf` -> `ValueError`. Catalog `NaN`/masked values -> `None` (missing), never `0.0`, `.filled(0)`, or a default. Missing values lead to `NOT_CHECKED`/`MANUAL_REVIEW` per SPEC, never `PASS`. Store catalog errors (e.g. PM errors) when present; they affect severity only if SPEC says so.
- Required numeric-helper tests: `TESTING.md` §2 (`tests/unit/`).

## Failure & Severity Rules
- Caller contract bugs (bad types, impossible schema states): raise exceptions.
- Missing optional inputs, HTTP timeouts/429/5xx, cache misses offline: return `Finding(..., severity="NOT_CHECKED", reason=...)` with provenance. Never return `PASS` on missing/failed lookups.
- Ambiguous matches: `MANUAL_REVIEW` or `WARN`.
- Adapters return `Unavailable(reason_code, reason, record)` for expected failures (timeout, 429/5xx, offline miss, stale disallowed, bad response); they do not raise. Invalid user files (`lightcurve_csv`) are input errors and raise `ValueError`. `api` maps it to `NOT_CHECKED`.
- Per-check severity rules and threshold key names: `SPEC.md` §3. Do not invent severities or defaults in code.

## Resilience & Observability
- Only adapters retry, through one shared helper using the SPEC §5 policy (limits from config). Never retry non-429 4xx or unparseable/schema-changed responses; those return `Unavailable(BAD_RESPONSE)`, logged at ERROR, never a crash or `PASS`.
- Inject clock, sleep, cache, and HTTP/catalog clients explicitly; no module-level singletons, and no `time.sleep`/`time.monotonic()`/`datetime.now()` outside the injected seams (`provenance.system_now`; `adapters.http_client.system_monotonic`/`system_sleep`, used only as defaults passed into `PoliteClient`). Every retry and fallback branch has a deterministic test with a fake sleep.
- Reports are deterministic: timings (`elapsed_ms`) and other volatile values go to logs only, never into `AuditReport`/provenance. Use the SPEC §4 field names (`release_or_snapshot`, `parameters`), not synonyms.
- Logging: stdlib `logging` with module loggers and explicit levels. The library never configures handlers or prints; only `cli` configures logging, to stderr. No secrets/headers in logs or fixtures.

## Data Licensing
Code is Apache-2.0; external catalogs and services (AAVSO VSX, ESA Gaia, IMCCE SkyBoT, CDS VizieR, and others such as SIMBAD) are not, and have their own terms. Keep the two separate:
- Never commit real catalog or service data: no dumps, VOTables, CSV extracts, or recorded responses. Real-object test data lives only in `$VARSTAR_PREFLIGHT_REAL_DATA_DIR` outside the repository; the repository holds reference notes (`tests/real/cases/`) with query URLs and checksums, never content (TESTING §5).
- Committed fixtures and examples are synthetic: built from scratch in the source's format, with clearly fake identifiers (`TEST J123456.7+123456`, `MOCK_OBJ_001`), so they are original and Apache-2.0. Do not derive them from real records.
- Write comments, docstrings, and messages in original prose; do not paste text from provider documentation (VSX FAQ, Gaia data model, IVOA/IMCCE specs). Link to it instead.
- Runtime queries follow SPEC §5 (standard endpoints, generic `User-Agent`, and the service limits: spacing, daily budget, cool-downs, shared across processes through `adapters.service_guard`). Every `PoliteClient` that can reach a real service gets a `ServiceGuard`; `guard=None` is for tests and recorded fixtures only. Never weaken the fixed bounds in `varstar_preflight.config` to make something work. Hosts come only from `config.KNOWN_HOSTS` (each service's main server and verified official HTTPS mirrors, SPEC §5 Mirrors); adding one is a SPEC change after checking it answers like the others. Reports carry provider acknowledgments via `citations` (SPEC §4), text taken only from the verified packaged files.

## Fixtures & IO
- Offline tests must use deterministic synthetic fixtures under `tests/fixtures/` with no live network calls.
- Tests reading real-object data carry `@pytest.mark.real_data` and skip when `VARSTAR_PREFLIGHT_REAL_DATA_DIR` is unset.
- Live API tests must carry `@pytest.mark.network`.
- Non-network tests run with sockets disabled (`pytest-socket`, configured in `pyproject.toml`).
- Tests inject `now` into `audit()`; no test may depend on wall-clock time (cache TTLs would make fixtures expire).
- Paths: `pathlib.Path`, `encoding="utf-8"`, no `shell=True` or OS-specific path separators.

## Required Verification Before Handoff
Run all four from the project venv (`python3 -m venv .venv && .venv/bin/pip install -e . --group dev -c dev-constraints.txt`; the system Python is externally managed) and report each exit status; do not short-circuit:
1. `ruff check .`
2. `ruff format --check .`
3. `mypy src/varstar_preflight`
4. `pytest -m "not network"`

Docs-only exemption: if the diff touches only `*.md`, `LICENSE`, or `NOTICE` (reference notes under `tests/real/cases/` are test data, not docs), report each of the four as `not applicable: docs-only change` (still list all four; never omit them silently). Any diff touching other files runs all four, with no exemption, once `pyproject.toml` exists.

Stop conditions:
- If a test fails, fix the code or document the exact failure; do not weaken assertions or delete golden cases to pass.
- Do not add runtime dependencies, plots, or new check IDs without updating `SPEC.md` (dependencies: §6.1 table and `pyproject.toml`) and `TESTING.md` in the same diff.
- Dev-tool versions change only by regenerating `dev-constraints.txt` (command in its header), never by hand-editing pins.
- Every PR/commit note must cite its `TP-NN` ID from `BACKLOG.md`.
