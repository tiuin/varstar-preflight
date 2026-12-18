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
pip install -e .
```

## Quick Start

Coordinates default to **ICRS / J2000 (degrees)**.

```bash
vsxlint --ra 123.456 --dec -45.678 --survey ASAS-SN
vsxlint --ra 123.456 --dec -45.678 --epoch-mjd 60000.0 --period 0.42 --amplitude 0.35 --survey ZTF
vsxlint --ra 123.456 --dec -45.678 --json report.json --plots
```

```python
from vsxlint import audit

report = audit(ra=123.456, dec=-45.678, frame="ICRS", epoch_mjd=60000.0, period=0.42, amplitude=0.35, survey="ZTF")
print(report.summary())
report.to_json("report.json")
```

## Checks & Outputs

- **Checks:** Epoch-propagated VSX cross-match (via Gaia proper motions), survey PSF contamination (`ASAS-SN`, `ZTF`, `ATLAS`, `TESS`, or custom radius), period-alias screening, SkyBoT minor-planet check, and metadata completeness.
- **Severities:** `PASS`, `WARN`, `FAIL`, `MANUAL_REVIEW`, `NOT_CHECKED` (used when a lookup is missing/unavailable rather than assuming a clean pass).
- **Caching:** Supports local snapshots and cached queries; no `aavso.org` HTML scraping.

## Data Sources & Terms

VSX (VizieR `B/vsx/vsx` or local snapshot), Gaia DR3/DR4, and IMCCE SkyBoT remain governed by their own licenses, terms, and citation rules.

## License & Disclaimer

- **Code:** Apache License, Version 2.0 (add the full `LICENSE` file before public release; no trademark grant for AAVSO/VSX).
- **Affiliation:** Unofficial, independent tool; not affiliated with or endorsed by AAVSO.
- **Disclaimer:** Assistance only; verify findings independently before submitting.
