# varstar-preflight

Checks a variable-star candidate before you submit it to the AAVSO [International Variable Star Index](https://vsx.aavso.org) (VSX). An independent project, not affiliated with or endorsed by the AAVSO: use it alongside your own judgement.

## Why

Spotting a new variable in survey data is often the easy part. Confirming that it is new, and really variable, takes checks that are tedious by hand and easy to get wrong:

- Is it already in VSX, perhaps at a position that no longer matches because the star has a large proper motion?
- Does the signal come from a brighter neighbor in the same survey aperture? This is common with ASAS-SN's 8″ and TESS's 21″ pixels.
- Is the period an alias: half or double the true one, or an artifact of observing once a night or once a month?
- Was a single bright night an asteroid passing through?
- Is the star within the survey's useful magnitude range, or likely saturated or too noisy?
- Is the submission missing something a moderator will ask for?

These are among the most common avoidable reasons a submission is sent back. varstar-preflight runs these checks against public catalogs (Gaia, VSX through VizieR, IMCCE SkyBoT) and produces a report to keep while you prepare the submission.

The [user guide](docs/guide.md) explains the concepts, each check and how to read a report. The [specification](SPEC.md) is the authoritative description of what the tool does.

## Who it is for

Anyone who wants a second opinion before a VSX submission: amateur and professional observers, students, researchers. It is a command-line tool and a Python library; a simple local web interface may follow.

## What it is not

varstar-preflight assists; it does not decide.

- It only reads public catalogs. It never submits anything, to VSX or anywhere else, and never logs in for you: submitting is always your own action on the VSX site.
- It never declares a discovery, and a clean report does not mean a submission will be accepted. A report with failures is something to possibly check further. You and the VSX moderators have the final word on decisions, using your own judgement.
- When it cannot check something (a service is down, an input is missing), it says so instead of passing.
- It does not analyse light curves: no period search, plots or classification. Use a tool such as AAVSO's [VStar](https://github.com/AAVSO/VStar) for that, then check the result here. It reads your light-curve CSV only to count the data points.
- It uses no AI, and it does not write your submission's fields or remarks; it only checks what you give it.
- What it treats as required for a submission is the maintainer's best-effort reading of the public VSX and survey pages, not reviewed by VSX moderators or the AAVSO. It can be wrong or out of date; the VSX guidelines and the moderators take precedence. [DATA_SOURCES.md](DATA_SOURCES.md) lists the pages read and how each was interpreted.

## Before you submit

varstar-preflight covers only part of what VSX asks for. Before your first submission, read the [VSX submission guidelines](https://vsx.aavso.org/index.php?view=about.notice), the [FAQ](https://vsx.aavso.org/index.php?view=about.faq), the [VSX Manual (PDF)](https://vsx.aavso.org/_images/Manual.pdf) and AAVSO's [How to report new variable star discoveries](https://www.aavso.org/how-report-new-variable-star-discoveries), and the moderators' advice in this [forum post (2026-07-27)](https://forums.aavso.org/t/new-people-submitting-to-vsx-things-to-keep-in-mind/4856) and [blog post (2026-11-24)](https://aavso.org/blog/ai-and-vsx/).

## Status

Version 1.2.0, on GitHub only (not on PyPI or conda-forge). All seven checks work. Runs are offline by default and use only cached data, so on a fresh install the catalog checks (VSX, known-variable catalogs, Gaia blending, minor planets) report `NOT_CHECKED` until you run with `--online` (`offline=False` in the library).

Not yet complete, pending CDS: SIMBAD is not searched yet, and CDS's recommended citation sentences are not yet confirmed. CDS's servers in Strasbourg have been down since a security incident in November 2026; VizieR's mirrors still answer, so the VSX and known-variable checks work. Both items will be completed once CDS is reachable again ([DATA_SOURCES.md](DATA_SOURCES.md), BACKLOG TP-45 and TP-03).

## Install

New to Python or the command line, or on Windows or macOS? Follow the step-by-step [installation page](docs/install.md). It ends with a first real check. Only Linux (Ubuntu) is tested so far.

In short, on Linux or macOS with Python 3.11 or newer:

```bash
python3 -m venv ~/varstar-preflight
source ~/varstar-preflight/bin/activate      # again in each new terminal
pip install https://github.com/tiuin/varstar-preflight/archive/refs/tags/v1.2.0.zip
```

To work on the code, install from a clone with the pinned development tools:

```bash
git clone https://github.com/tiuin/varstar-preflight.git
cd varstar-preflight
python3 -m venv .venv
source .venv/bin/activate
pip install -e . --group dev -c dev-constraints.txt
```

## Quick start

Give the position in decimal degrees or sexagesimal (RA in hours, Dec in degrees), and whatever you know about the candidate:

```bash
varstar-preflight --ra 123.456 --dec -45.678 --survey ASAS-SN    # cached data only
varstar-preflight --ra 08:13:49.44 --dec -45:40:40.8 --online \
        --survey ZTF --survey-id "ZTF18abcdefg" --references 2019PASP..131a8003M \
        --variability-type EW --variability-kind periodic \
        --period-days 0.42 --ephemeris-epoch-hjd-utc 2460000.4321 \
        --max-mag 14.10 --min-mag 14.45 --range-band g \
        --json report.json
```

Add `--lightcurve-csv lc.csv` to count the light curve's data rows against the required minimum (columns `time_mjd_utc`, `mag`, optional `mag_err`; times as MJD on the UTC scale).

The second audit, from Python:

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
- `NOT_CHECKED`: the check could not run; the reason is given. It never counts as a pass.

The exit code summarizes the run for scripts: `1` at least one `FAIL`, `4` manual review needed, `0` otherwise (warnings and `NOT_CHECKED` included, so read the report), `2` invalid input, `3` internal error.

Every report records the catalog releases, query times, thresholds and configuration hash it used, so a result can be reproduced and explained later. [EXAMPLES.md](EXAMPLES.md) shows a complete terminal summary and links to a full JSON report.

### Network use

Nothing is sent unless you pass `--online`, on every run that may query a service; the choice is never saved. Each `--online` run first prints the providers' data terms in brief (see [Data sources and credit](#data-sources-and-credit)), which you are responsible for following. The Python library is offline too unless you pass `offline=False` to `audit()`.

The services (VizieR at CfA, IDIA and CDS for VSX, the known-variable catalogs and Gaia DR3; the ESA Gaia archive, and IRSA last, for Gaia; SkyBoT at IMCCE/LTE) are online publicly, so varstar-preflight tries to be a polite client: requests to each service are at least 15 seconds apart, at most 100 a day for VizieR and 50 for the others, and paused for 10 to 30 minutes after any error. These limits are shared by every run on your account, kept in the cache directory, and can be made stricter in your config but not looser than fixed bounds (SPEC §5).

Official mirrors are asked first, to spare the main servers: VizieR queries go to the mirrors at CfA (Harvard) and IDIA (Cape Town), and to CDS only if both fail. A failing host is rested and the next one tried. If a host keeps failing for a day or more, the report asks you to [open an issue](https://github.com/tiuin/varstar-preflight/issues): it may be down for longer, have moved, or have closed. The `mirrors` setting can reorder or drop the known hosts, but not add others.

### Offline use and the cache

Every answer from a service is cached on your machine, one small JSON file per query, in a folder per service. A run without `--online` reads only the cache and sends nothing, so the usual pattern is: check a candidate once with `--online`, then rerun offline as often as you like, for example after changing the magnitudes or the period. A check whose data is not cached reports `NOT_CHECKED` (`OFFLINE_MISS`).

- **Where:** `$VARSTAR_PREFLIGHT_CACHE_DIR` if set (an absolute path), otherwise your user cache directory (`~/.cache/varstar-preflight` on Linux). The shared service limits live there too, under `services/`.
- **How long:** each service has its own freshness period, `ttl_days` (VSX changes often and is refreshed soonest; a Gaia release never changes). Online, an expired entry is fetched again; if that fails, the old one is used and the report says so (`STALE_FALLBACK`). Offline, an expired entry is used but marked `STALE_OFFLINE`, and the check cannot report `PASS`; set `allow_stale_offline = false` to get `NOT_CHECKED` instead.
- **Clearing it:** delete the `gaia/`, `vsx/`, `known_variables/` and `skybot/` folders; the next `--online` run fetches the answers again. Keep `services/`: it holds the shared service limits. If a report says one of its files is damaged, online checks for that service stop until you delete the file it names; look at it first, and leave some time before going online again, because the record of recent requests is lost.

Settings such as `ttl_days` go in a TOML file passed with `--config` (`audit(config=...)` in Python); [`default_config.toml`](src/varstar_preflight/default_config.toml) lists every key and its default.

### Known limits

Real data is incomplete and sometimes wrong. The guide's [Quirks and assumptions](docs/guide.md#quirks-and-assumptions) explains how the tool handles that, and its [Known issues](docs/guide.md#known-issues) lists what can hide a real problem. The most important points:

- **A `PASS` is not proof.** It means the tool found nothing in the data it could read.
- **Your position is taken as J2000** unless you give its epoch with `--coord-epoch-mjd-utc`.
- **The minor-planet check can miss** comets and asteroids passing close to Earth.
- **VSX data can lag.** VSX is read through VizieR, which is normally a few weeks behind the live index. On 2026-12-31 its copy was over two months old (dated 2026-10-18), possibly because of the CDS outage. Before you submit, search the [live VSX](https://vsx.aavso.org) yourself. "No match" means no match in the VizieR release and mirror named in the report.
- **The tool does not check that the object is a star.** A galaxy can pass every catalog check: look at a sky image of the position.
- **Not checked:** literature beyond VSX, plots, and the variability type against the VSX type list. Every completeness result lists these as `unchecked_requirements`.
- **Old VSX positions.** VSX does not record the epoch of each position, so the duplicate check follows the star's proper-motion track from 1990 to the Gaia epoch. Positions from older plate catalogs can fall outside that range; widen it with the `vsx_track_epoch_range_jyear` setting.

## Data sources and credit

The code is free to use under Apache-2.0, but the data it fetches is not covered by that license: Gaia, VSX and SkyBoT data stay under their providers' own terms and citation requirements, and several of them limit commercial use. You are responsible for following those terms. [DATA_SOURCES.md](DATA_SOURCES.md) gives each provider's terms, credit lines and pages, which are authoritative; see also [NOTICE](NOTICE).

Each report lists, in `citations`, the sources whose data it used, with their credit lines and a one-line summary of their terms; the terminal summary shows a short credit for each, or the full texts with `--full-citations`, and every `--online` run shows the terms. If you publish or share results, use the full texts. This repository contains no catalog data: tests use synthetic data, and real-star test data is kept outside the repository.

## Documentation

- [`docs/`](docs/): the [installation page](docs/install.md), the [user guide](docs/guide.md) (concepts, the seven checks, verdicts and what to do about them, which inputs matter) and the [architecture](docs/architecture.md) (how the code is organized).
- [CHANGELOG.md](CHANGELOG.md): what you need to know when you update.
- [SPEC.md](SPEC.md): the authoritative rules. [EXAMPLES.md](EXAMPLES.md): a complete example report.
- [DATA_SOURCES.md](DATA_SOURCES.md): each data provider's terms, credits and the pages read.
- [CONTRIBUTING.md](CONTRIBUTING.md): how to contribute; [TESTING.md](TESTING.md) and [AGENTS.md](AGENTS.md) hold the engineering rules.
- [`schemas/`](schemas/): JSON Schemas for the input, report and requirements-profile formats.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md).

## Thank you

This project builds on the work of the many experts and organizations who made the study of variable stars a science, such as in [DATA_SOURCES.md](DATA_SOURCES.md).

As an 'aside':
- **[Friedrich Wilhelm Argelander](https://en.wikipedia.org/wiki/Friedrich_Wilhelm_Argelander)** (1799-1875), who compiled the Bonner Durchmusterung, devised the step method for estimating a variable star's brightness by eye, and began the letter scheme (R, S, T, ...) still used to name variable stars.
- **[Henrietta Swan Leavitt](https://en.wikipedia.org/wiki/Henrietta_Swan_Leavitt)** (1868-1921), who found thousands of variable stars on the Harvard plates and discovered the period-luminosity relation of Cepheids, which made them standard candles for measuring the distances of galaxies. Reading about her careful work was part of the inspiration for this project.

## License

Apache License 2.0. The software is provided "as is", with **no warranty of any kind, not even of fitness for a particular purpose, and no liability** for any use of it: see [DISCLAIMER.md](DISCLAIMER.md) and sections 7-8 of the [LICENSE](LICENSE). The license grants no rights to the AAVSO or VSX names: "VSX" and "The International Variable Star Index" are trademarks of the AAVSO.
