# VSXlint

A pre-flight check for variable-star candidates before they are submitted to the AAVSO [Variable Star Index](https://vsx.aavso.org) (VSX).

## Why

Spotting a new variable in survey data is often the easy part. Making sure it really is new, and really is variable, means working through a set of checks that are tedious by hand and easy to get wrong:

- Is the star already in VSX, perhaps at a position that no longer matches because the star has a large proper motion?
- Is the signal really coming from a brighter neighbor that falls in the same survey aperture? This is common with ASAS-SN's 8″ pixels and TESS's 21″ pixels.
- Is the period an alias of the true one: half or double, or an artifact of observing once a night or once a month?
- Was a single bright night just an asteroid passing through?
- Is the submission missing something a moderator will ask for?

These are some of the most common avoidable reasons a submission gets sent back. VSXlint runs those checks against public catalogs (Gaia, VSX through VizieR, and IMCCE SkyBoT) and produces a report you can read, keep, and refer to in your submission notes.

The background and the original MVP plan are in the [project proposal](project-proposal.md). The [specification](SPEC.md) is the current, authoritative description of what the tool does.

## Who it is for

Anyone preparing a VSX submission who wants a second opinion first: amateur and professional observers, students, and researchers. VSXlint is a command-line tool and a Python library. A simple local web interface may follow once the core checks have proven useful to real submitters.

## What it is not

VSXlint assists; it does not decide. It never submits anything to VSX and never declares a discovery, and a clean report does not mean a submission will be accepted. When it cannot check something (a service is down, an input is missing), it says so rather than passing quietly. VSX moderators have the final word.

## Status

Early development. The specification is settled and the core library is being built. The command and library run today, but only with `--offline` (`offline=True`), and with nothing cached yet, so the catalog checks (VSX, Gaia blending, minor planets) report `NOT_CHECKED`. The period-alias and completeness checks already work. Nothing is published on PyPI or conda-forge.

## Install from source

Requires Python 3.11 or newer.

```bash
git clone https://github.com/tiuin/vsxlint.git
cd vsxlint
python3 -m venv .venv
.venv/bin/pip install -e .
```

For development, install the pinned tools as well:

```bash
.venv/bin/pip install -e . --group dev -c dev-constraints.txt
```

## Quick start

Give the position in decimal degrees or sexagesimal (RA in hours, Dec in degrees), plus whatever you know about the candidate:

```bash
vsxlint --ra 123.456 --dec -45.678 --survey ASAS-SN
vsxlint --ra 08:13:49.44 --dec -45:40:40.8 --survey ZTF \
        --variability-kind periodic --period-days 0.42 --amplitude-mag 0.35 --band g
vsxlint --ra 123.456 --dec -45.678 --survey ZTF --json report.json --plots plots/
```

The same audit from Python:

```python
from pathlib import Path

from vsxlint import audit
from vsxlint.report import format_summary

report = audit(
    ra=123.456,
    dec=-45.678,
    survey="ZTF",
    variability_kind="periodic",
    period_days=0.42,
    amplitude_mag=0.35,
    band="g",
)
print(format_summary(report))
Path("report.json").write_text(report.to_json(), encoding="utf-8")
```

## Reading a report

Each check ends with one verdict:

- `PASS`: nothing found.
- `WARN`: worth a look before submitting.
- `FAIL`: a likely problem, such as an existing VSX entry at the same position.
- `MANUAL_REVIEW`: the tool cannot tell; a person needs to decide.
- `NOT_CHECKED`: the check could not run, with the reason given. It never counts as a pass.

The command's exit code summarizes the run for scripts: `0` nothing needs attention beyond warnings, `1` at least one `FAIL`, `4` manual review needed, `2` invalid input, `3` internal error.

Every report records the catalog releases, query times, thresholds, and configuration hash it used, so a result can be reproduced and explained later. Queries are cached, and `--offline` reruns an audit from the cache alone.

### Known limits

- **VSX data can lag.** VSX is read from its VizieR mirror, which may be a few days behind the live index. "No match" means no match in the mirror release named in the report.
- **Old VSX positions.** VSX does not record the epoch of each position, so the duplicate check follows the star's proper-motion track from 1990 to the Gaia epoch. Entries whose positions come from older plate catalogs can fall outside that range; widen it with the `vsx_track_epoch_range_jyear` setting.

## Data sources and credit

VSX, Gaia, and SkyBoT data remain under their providers' own terms and citation requirements, not under this project's license. See [DATA_SOURCES.md](DATA_SOURCES.md) and [NOTICE](NOTICE). This repository contains no catalog data: tests use synthetic data, and checks against real stars are kept outside the repository.

Contributions are welcome; see [CONTRIBUTING.md](CONTRIBUTING.md).

## License

Apache License 2.0. VSXlint is an independent project, not affiliated with or endorsed by the AAVSO, and the license grants no rights to the AAVSO or VSX names.
