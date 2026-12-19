# varstar-preflight

A pre-flight checking tool for variable-star candidate data before they are submitted to e.g. the AAVSO [Variable Star Index](https://vsx.aavso.org) (VSX). This is an independent hobbyist project. It is not affiliated with or endorsed by the AAVSO in any way. It is meant to be helpful and useful, but please use it with your own judgement and skill.

## Why

Spotting a new variable in survey data is often the easy part. Making sure it really is new, and really is variable, means working through a set of checks that are tedious by hand and easy to get wrong:

- Is the star already in VSX, perhaps at a position that no longer matches because the star has a large proper motion?
- Is the signal really coming from a brighter neighbor that falls in the same survey aperture? This is common with ASAS-SN's 8″ pixels and TESS's 21″ pixels.
- Is the period an alias of the true one: half or double, or an artifact of observing once a night or once a month?
- Was a single bright night just an asteroid passing through?
- Is the star within the survey's useful magnitude range, or is the data likely saturated or too noisy?
- Is the submission missing something a moderator will ask for?

These are some of the most common avoidable reasons a submission gets sent back. varstar-preflight runs those checks against public catalogs (Gaia, VSX through VizieR, and IMCCE SkyBoT) and produces a report you can read and keep while you prepare the submission yourself.

The background and the original MVP plan are in the [project proposal](project-proposal.md). The [specification](SPEC.md) is the current, authoritative description of what the tool does.

## Who it is for

Anyone preparing a VSX submission who wants a second opinion first: amateur and professional observers, students, and researchers. varstar-preflight is a command-line tool and a Python library. A simple local web interface may follow once the core checks have proven useful to real submitters.

## What it is not

varstar-preflight assists; it does not decide. It is a checker only: it never submits anything to VSX (or anywhere else), never logs in on your behalf, and never declares a discovery. It only reads public catalogs, and submitting is always something you do yourself on the VSX site. A clean report does not mean a submission will be accepted. When it cannot check something (a service is down, an input is missing), it says so rather than passing quietly. VSX moderators have the final word.

It is a hobbyist's best effort. What it treats as required for a VSX submission is the maintainer's own reading of AAVSO's public VSX pages and the surveys' pages, not reviewed by VSX moderators or AAVSO, and it can be wrong or out of date. The VSX guidelines and the moderators always take precedence; see [DATA_SOURCES.md](DATA_SOURCES.md) for the pages read and how each was interpreted.

## Before you submit

varstar-preflight covers only part of what VSX asks for. Read the [VSX submission guidelines](https://vsx.aavso.org/index.php?view=about.notice) and the [FAQ](https://vsx.aavso.org/index.php?view=about.faq) before your first submission. Points the VSX moderators stress (guidelines; [forum post, 2026-07-27](https://forums.aavso.org/t/new-people-submitting-to-vsx-things-to-keep-in-mind/4856); [blog post, 2026-11-24](https://aavso.org/blog/ai-and-vsx/)):

- **Check the literature, not just VSX.** VSX is not complete; search VizieR and SIMBAD too. varstar-preflight does not do this yet.
- **Give the survey ID and references** for survey data (ZTF, TESS, ASAS-SN, ...).
- **Keep remarks short.** Remarks are only for facts the form fields cannot hold. Do not paste varstar-preflight output or explanations of your method into them.
- **Submit slowly.** First-time submitters get one submission until it is approved; after that, at most five stars per week. Wait for feedback before submitting more.
- **VSX 2.0** (announced for 2027) will add mandatory fields and automated checks of its own; varstar-preflight will follow it with a new requirements profile.

## Status

Early development. The specification is settled and the core library is being built. All six checks work. The command and library are offline by default: they use only data already in the local cache, so on a fresh install the catalog checks (VSX, Gaia blending, minor planets) report `NOT_CHECKED` until you run with `--online` (`offline=False` in the library). Nothing is published on PyPI or conda-forge.

## Install from source

Requires Python 3.11 or newer.

```bash
git clone https://github.com/tiuin/varstar-preflight.git
cd varstar-preflight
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
varstar-preflight --ra 123.456 --dec -45.678 --survey ASAS-SN    # cached data only
varstar-preflight --ra 08:13:49.44 --dec -45:40:40.8 --online \
        --survey ZTF --survey-id "ZTF18abcdefg" --references 2019PASP..131a8003M \
        --variability-type EW --variability-kind periodic \
        --period-days 0.42 --ephemeris-epoch-hjd-utc 2460000.4321 \
        --max-mag 14.10 --min-mag 14.45 --range-band g \
        --json report.json
```

Add `--lightcurve-csv lc.csv` to have the light curve's rows counted against the minimum (CSV columns `time_mjd_utc`, `mag`, optional `mag_err`; times as MJD on the UTC scale).

The same audit from Python:

```python
from pathlib import Path

from varstar_preflight import audit
from varstar_preflight.report import format_summary

report = audit(
    ra=123.456,
    dec=-45.678,
    survey="ZTF",
    survey_id="ZTF18abcdefg",
    references=["2019PASP..131a8003M"],
    variability_type="EW",
    variability_kind="periodic",
    period_days=0.42,
    ephemeris_epoch_hjd_utc=2460000.4321,
    max_mag=14.10,
    min_mag=14.45,
    range_band="g",
    offline=False,  # query the services; the default is cached data only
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

Every report records the catalog releases, query times, thresholds, and configuration hash it used, so a result can be reproduced and explained later. [EXAMPLES.md](EXAMPLES.md) shows a complete terminal summary and links to a full JSON report.

### Network use

varstar-preflight can optionally query public services (Gaia at ESA, VizieR at CfA, IDIA and CDS for VSX, SkyBoT at IMCCE/LTE), so it is built to be a polite client. Nothing is sent unless you ask with `--online`. Even then, requests to each service are spaced at least 15 seconds apart, capped at 50 per service per day, and paused for 10 to 30 minutes after any error. These limits are shared by every varstar-preflight run on your account and are kept in the cache directory. Your config can make them stricter but not looser than fixed bounds (SPEC §5).

Where a service has a well-known official mirror, the mirror(s) are asked first, to spare the main server: VSX goes to the VizieR mirrors at CfA (Harvard) and IDIA (Cape Town), and to CDS only if both fail. A failing host is rested and the next one is tried. If a host keeps failing for a day or more, the report asks you to [open an issue](https://github.com/tiuin/varstar-preflight/issues), since it may have moved, have temporary or longer lasting availability issues, or be closed. You can reorder the known mirrors with the `mirrors` setting, but not add others from the CLI.

`--online` is needed on every run that may query a service; the choice is never saved. Each `--online` run first prints a short summary of each Data Source provider's data terms (see [Data sources and credit](#data-sources-and-credit)) and that you are responsible for following those (opt-in by you). The Python library is offline too unless you pass `offline=False` to `audit()`.

### Offline use and the cache

Every answer from a service is cached on your machine, one small JSON file per query, in a folder per service. A run without `--online` reads the cache only and sends nothing, so the usual pattern is: check a candidate once with `--online`, then rerun offline as often as you like, for example after changing magnitudes or the period. A check whose data is not in the cache reports `NOT_CHECKED` (`OFFLINE_MISS`); it never passes.

- **Where:** `$VARSTAR_PREFLIGHT_CACHE_DIR` if you set it (an absolute path), otherwise your user cache directory (`~/.cache/varstar-preflight` on Linux). The shared service limits live there too, under `services/`.
- **How long:** each service has its own freshness period, the `ttl_days` setting (VSX changes often and is refreshed soonest; a Gaia release never changes). Online, an expired entry is fetched again, and if that fails the old one is used and the report says so (`STALE_FALLBACK`). Offline, an expired entry is still used but marked `STALE_OFFLINE`, and such a check never reports `PASS`; set `allow_stale_offline = false` to get `NOT_CHECKED` instead.
- **Clearing it:** delete the `gaia/`, `vsx/` and `skybot/` folders in it, which hold the cached answers; the next `--online` run fetches them again. Leave `services/` in place: it holds the shared service limits.

Settings such as `ttl_days` go in a TOML file passed with `--config` (`audit(config=...)` from Python); every key and its default is in [`default_config.toml`](src/varstar_preflight/default_config.toml).

### Known limits

- **VSX data can lag.** VSX data is read from VizieR, which may be a few days behind the live index. "No match" means no match in the VizieR release (and mirror) named in the report.
- **Literature beyond VSX is not checked**, nor are plots or the variability type against the VSX type list. Every completeness result lists these as `unchecked_requirements`.
- **Old VSX positions.** VSX does not record the epoch of each position, so the duplicate check follows the star's proper-motion track from 1990 to the Gaia epoch. Entries whose positions come from older plate catalogs can fall outside that range; widen it with the `vsx_track_epoch_range_jyear` setting.

## Data sources and credit

VSX, Gaia, and SkyBoT data remain under their providers' own terms and citation requirements, not under this project's license. See [DATA_SOURCES.md](DATA_SOURCES.md) and [NOTICE](NOTICE).

**Data terms in brief.** The code is free to use under Apache-2.0, but several of the data sources it queries limit commercial use. Every `--online` run shows these terms first, and you are responsible for following each provider's terms; this table is a summary, not legal advice, and the providers' own pages (linked in DATA_SOURCES.md) govern.

| Source | Provider | Credit | Commercial use |
| --- | --- | --- | --- |
| Gaia | ESA / Gaia DPAC | Required (CC BY-NC 3.0 IGO) | Not covered by the licence; ESA's ESDC terms apply |
| VSX via VizieR | AAVSO, read through CDS VizieR | Required: VSX and CDS/VizieR | AAVSO allows VSX material for personal, non-commercial use only |
| SkyBoT | IMCCE (LTE, Paris Observatory) | Required | Needs IMCCE's authorization |

Reports list the sources whose data they used, with the credit and these terms, in `citations`; the terminal summary shows them too. This repository contains no catalog data: tests use synthetic data, and checks against real stars are kept outside the repository.

## Contributing to this project
See [CONTRIBUTING.md](CONTRIBUTING.md).

## Thank you

This hobbyist project stands on the shoulders of the work of the many people and organizations who made the study of variable stars into a science.
The project acknowledges the ongoing important foundational work of all the public services and [DATA_SOURCES.md](DATA_SOURCES.md) in this area.

And in passing...
- **[Friedrich Wilhelm Argelander](https://en.wikipedia.org/wiki/Friedrich_Wilhelm_Argelander)** (1799-1875), who compiled the Bonner Durchmusterung, devised the step method for estimating a variable star's brightness by eye, and began the letter scheme (R, S, T, ...) still used to name variable stars.
- **[Henrietta Swan Leavitt](https://en.wikipedia.org/wiki/Henrietta_Swan_Leavitt)** (1868-1921), who found thousands of variable stars on the Harvard plates and discovered the period-luminosity relation of Cepheids, which made them standard candles for measuring the distances of galaxies. Reading about her careful work with variable stars was part of the inspiration for trying this hobbyist project.

## License

Apache License 2.0. The software is provided "as is", with **no warranty of any kind, not even of fitness for a particular purpose, and no liability** for any use of it: see [DISCLAIMER.md](DISCLAIMER.md) and sections 7-8 of the [LICENSE](LICENSE). varstar-preflight is an independent hobbyist project, not affiliated with or endorsed by the AAVSO in any way, and the license grants no rights to the AAVSO or VSX names. "VSX" and "The International Variable Star Index" are trademarks of the AAVSO.
