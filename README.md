# VSXlint

Pre-submission linter for the AAVSO Variable Star Index (VSX). `vsxlint` is a local-first CLI tool and Python library that audits variable-star candidates before submission to catch preventable issues:

- Duplicate or proper-motion-shifted VSX entries
- PSF blends and flux contamination from neighbors
- Trivial period aliases
- Passing asteroids or minor planets (SkyBoT)
- Incomplete or malformed submission metadata

It never submits to VSX and never claims discoveries.

## Status

MVP spec is locked; implementation is in progress. PyPI and `conda-forge` packages are not published yet.

## Install (From Source)

```bash
git clone https://github.com/tiuin/vsxlint.git
cd vsxlint
python3 -m venv .venv
.venv/bin/pip install -e .              # users
.venv/bin/pip install -e . --group dev -c dev-constraints.txt  # development: pinned ruff, mypy, pytest
```

Requires Python 3.11 or newer.

## Quick Start

Coordinates default to **ICRS / J2000 (degrees)**.

```bash
vsxlint --ra 123.456 --dec -45.678 --survey ASAS-SN
vsxlint --ra 123.456 --dec -45.678 --coord-epoch-mjd-utc 60000.0 --period-days 0.42 --amplitude-mag 0.35 --survey ZTF
vsxlint --ra 123.456 --dec -45.678 --survey ZTF --json report.json --plots plots/
```

```python
from vsxlint import audit

report = audit(
    ra=123.456,
    dec=-45.678,
    coord_epoch_mjd_utc=60000.0,
    period_days=0.42,
    amplitude_mag=0.35,
    survey="ZTF",
)
print(report.summary())
report.to_json("report.json")
```

## Checks & Outputs

- **Checks:** Epoch-propagated VSX cross-match (via Gaia proper motions), survey PSF contamination (`ASAS-SN`, `ZTF`, `ATLAS`, `TESS`, or custom radius), period-alias screening, SkyBoT minor-planet check, and metadata completeness.
- **Known limit (VSX positions):** VSX does not record each entry's position epoch, so the cross-match follows the star's proper-motion track from 1990.0 to the Gaia epoch. VSX entries whose positions come from older catalogs (e.g. photographic plates) can fall outside that range; widen it with the config key `vsx_track_epoch_range_jyear`.
- **Severities:** `PASS`, `WARN`, `FAIL`, `MANUAL_REVIEW`, `NOT_CHECKED` (used when a lookup is missing/unavailable rather than assuming a clean pass).
- **Caching:** Cached queries (per-source TTL) and `--offline` replay; no `aavso.org` HTML scraping. VSX data comes from the VizieR `B/vsx/vsx` mirror, which can lag the live VSX: "no match" means no match in the dated mirror release recorded in the report.
- **Exit codes:** `0` no `FAIL` or `MANUAL_REVIEW`; `1` at least one `FAIL`; `4` needs manual review (no `FAIL`); `2` invalid input; `3` internal error.

## Data Sources & Terms

VSX (via VizieR `B/vsx/vsx`), Gaia DR3/DR4, and IMCCE SkyBoT remain governed by their own licenses, terms, and citation rules, not by Apache-2.0. See [DATA_SOURCES.md](DATA_SOURCES.md) and [NOTICE](NOTICE). This repository contains no catalog data: tests are synthetic, and real-object test data is kept outside the repository and referenced by URL. Contributing: [CONTRIBUTING.md](CONTRIBUTING.md).

## License & Disclaimer

- **Code:** Apache License, Version 2.0 -- no trademark grant for AAVSO/VSX.
- **Affiliation:** Unofficial, independent tool; not affiliated with or endorsed by AAVSO.
- **Disclaimer:** Assistance only; verify findings independently before submitting.
