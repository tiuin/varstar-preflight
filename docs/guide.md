# varstar-preflight user guide

This guide explains what varstar-preflight does and how to read its results. To install it, see the [installation page](install.md). This guide sits between the [README](../README.md) (overview and quick start) and the [specification](../SPEC.md) (the exact rules). Where this guide and the SPEC differ, the SPEC is right. Numbers quoted here are defaults; every one can be changed in a config file (see [Configuration](#configuration)).

## Concepts

varstar-preflight checks one candidate variable star before you submit it to [VSX](https://vsx.aavso.org), the AAVSO's International Variable Star Index. It reads public catalogs; it never submits anything.

- **Audit:** one check of one candidate. Running the `varstar-preflight` command once, or calling `audit()` in Python once, is one audit.
- **Input:** what you tell the tool about the candidate. Only the sky position is required. Everything else is optional, but most checks need some of it (see [What to give](#what-to-give)). Invalid input, such as a declination of 95° or a minimum brighter than the maximum, stops the audit with an error before anything is queried.
- **Target:** the Gaia star the tool decides your position refers to. Gaia is the European Space Agency's star catalog, with precise positions, proper motions (how fast a star moves across the sky) and brightnesses. Several checks start from the target.
- **Check:** one question the audit answers. There are seven, described [below](#the-seven-checks).
- **Finding:** the answer to one check. It has:
  - a **severity** (the verdict below);
  - a one-line summary and a reason in plain words;
  - the measured values (`metrics`);
  - its **provenance**: which catalog data it used and which thresholds applied.
- **Report:** the result of one audit: one finding per check, an overall verdict, a copy of your input, and the credits the data providers ask for (`citations`). The terminal shows a summary; `--json report.json` saves the full report.
- **Requirements profile:** the list of fields a VSX submission must include. The `COMPLETENESS` check compares your input with it. VSX publishes no versioned list, so the profile is this project's own reading of the VSX guidelines, named by date (for example `requirements-2026-12-19`).
- **Cache:** every answer from a catalog is saved on your machine. Runs are offline unless you pass `--online`, and offline runs use only the cache (see the README's [Offline use and the cache](../README.md#offline-use-and-the-cache)).

### Verdicts

| Severity | Meaning | Typical action |
| --- | --- | --- |
| `PASS` | Nothing found. | None, but a pass is not proof: see the reason. |
| `WARN` | Something worth a look. | Read the reason and decide. |
| `FAIL` | A likely problem. | Resolve it before submitting. |
| `MANUAL_REVIEW` | The tool cannot tell. | Look yourself, using the metrics and reason. |
| `NOT_CHECKED` | The check could not run. | Read the reason code (below) and fix the cause if you can. |

The overall verdict is the worst of the seven, in the order `FAIL`, `MANUAL_REVIEW`, `WARN`, `NOT_CHECKED`, `PASS`. A report with any unchecked item is never overall `PASS`.

**A complete submission can still show `NOT_CHECKED` overall**, and that is no fault of yours. A star without a period has nothing for `PERIOD_ALIAS` to check, and without `--peak-epoch-mjd-utc` the minor-planet check does not run. If those are the only unchecked items and they don't apply to your star, nothing was found against it.

A `NOT_CHECKED` finding always gives a reason code:

| Reason code | Cause | What to do |
| --- | --- | --- |
| `INPUT_MISSING` | You did not give an input this check needs. | Give it, if you have it. |
| `OFFLINE_MISS` | Offline, and the answer is not in the cache. | Run once with `--online`. |
| `TIMEOUT`, `SERVER_ERROR`, `RATE_LIMITED` | The service did not answer, failed, or asked the tool to slow down. | Try again later; the tool rests a failing service for 10 to 30 minutes. |
| `BAD_RESPONSE` | The service answered something the tool could not read. | Try later; if it persists, [open an issue](https://github.com/tiuin/varstar-preflight/issues). |
| `STALE_DISALLOWED` | Offline, the cached answer has expired, and your config forbids using it. | Run with `--online`. |

A finding built on an expired cached answer is never `PASS`: it is capped at `WARN` and says so.

## The seven checks

The report lists them in this order. The first four share one step, finding the target.

**Finding the target.** The tool queries Gaia around your position and picks the nearest star within 2″, after moving every Gaia star along its proper motion to your position's epoch (`--coord-epoch-mjd-utc`, default J2000). The outcome is shown as `Gaia DR3 target:` in the summary (naming the release queried):

- `RESOLVED`: one clear match.
- `NONE`: no star within 2″. If a Gaia star without a proper motion lies a little further out, the reason names it: a fast-moving star can be there because Gaia measured it in 2016. Mira is an example. Compare the two yourself. If VSX has nothing there either, the position may be mistyped, and the report says what to check: RA in degrees or in hours, the sign of Dec, and the epoch for a fast star.
- `AMBIGUOUS`: a second star also within 1″ of your position.
- `PM_UNKNOWN`: the match has no proper motion in Gaia.
- `UNAVAILABLE`: Gaia could not be queried.

**Gaia release.** DR3 is the default. `--gaia-release DR4` uses Gaia DR4 instead, as an experiment: DR4 was released on 2026-12-02 and ESA is still updating it ([known issues](https://www.cosmos.esa.int/web/gaia/dr4-known-issues)), so the summary flags it. Compare with a DR3 run before relying on it.

Anything but `RESOLVED` means `VSX_CROSSMATCH` and `PSF_CONTAMINATION` cannot pass: check your position.

### 1. `VSX_CROSSMATCH`: is it already in VSX?

Searches VSX around your position. Stars move, and VSX does not record the epoch of each position, so for a resolved target the tool also follows the star's track from 1990 to the Gaia epoch and measures each VSX entry's distance to the nearest point on it.

- `FAIL`: a VSX entry within 2″. Very likely the same star: compare with that entry before submitting.
- `WARN`: an entry within 16″. Possibly the same star; check the entry.
- `PASS`: no entry within 16″, and the target was resolved.
- `MANUAL_REVIEW` or `WARN`: no match, but the target was not resolved, so a moving star's old VSX position may have been missed.

Metric `matched_only_after_propagation` is true when the match was found only by following the star's motion. VSX is read through VizieR, which is normally a few weeks behind the live index, and sometimes more (see [Known issues](#known-issues)).

### 2. `KNOWN_VARIABLES`: is it already in another variable-star catalog?

VSX is not complete, so a star missing from VSX may still be published. This check searches four large catalogs of variable stars on VizieR, within 16″ of the target's Gaia position (or of your position when there is no Gaia target): Gaia DR3 variability, ZTF periodic variables, ATLAS variables, and ASAS-SN variables.

- `WARN`: at least one entry; the metric `entries` lists each with its catalog, name, distance, type and period. If one is your star, it is already published: cite that catalog, compare its type and period with yours, and check that VSX does not list it under another name.
- `PASS`: none of the four lists it, or only ATLAS does and calls it "dubious" itself. ATLAS gives that label to over 90% of its entries, and most of those are not real variables. The reason names them, so you can still look.

Either way, SIMBAD and the wider literature are not searched: check them yourself.

### 3. `PSF_CONTAMINATION`: is a neighbour blending in?

Survey pixels are large, so the light of nearby stars mixes with your target's. This check adds up the Gaia brightness of every neighbour within the survey's blending radius (ASAS-SN 30″, ATLAS 8″, ZTF 4″, TESS 120″), or within `--radius-arcsec` for your own data, as a ratio of the target's brightness (`flux_ratio_total`).

- `FAIL`: the neighbours inside the survey's own aperture (ASAS-SN 17″, ATLAS 7″, ZTF 2″, TESS 120″) are together at least as bright as the target (`flux_ratio_aperture` ≥ 1). With `--radius-arcsec`, your whole radius counts as the aperture.
- `WARN`: all neighbours together add at least 10% (`flux_ratio_total` ≥ 0.1), or the brightest neighbour could produce your amplitude by varying by 50% or less.
- `MANUAL_REVIEW`: a brightness is missing in Gaia, or the target is not resolved.
- `NOT_CHECKED` (`INPUT_MISSING`): neither `--survey` nor `--radius-arcsec` given.

Blending also dilutes the amplitude you measure, so the true amplitude may be larger.

### 4. `PERIOD_ALIAS`: is the period an artifact?

Needs `--period-days`. Two tests, each within 0.5% of the period:

- **Trap values (`WARN`):** half, once or twice a sidereal day (0.997 d) or a lunar month (29.53 d). Observing once a night or once a month makes these periods appear in data that does not have them.
- **Against the VSX period (`MANUAL_REVIEW`):** if `VSX_CROSSMATCH` matched an entry with a period, is yours half or double it, or a daily or monthly alias of it? One of the two periods may be wrong. Below about 3.5 hours, a period and its monthly aliases are very close together, so give your period with all its reliable digits: with too few, the check cannot tell them apart and asks for a review.
- **Wrong unit (`WARN`):** is your period 24 or 1440 times the VSX period? Then it was probably typed in hours or minutes instead of days.

A period that is simply different from the VSX period still gets `PASS`, because it is not an alias; the reason then names both periods, so compare them.

The metric `alias_candidates` lists the periods your signal could really have if it is an alias.

### 5. `SSO_SKYBOT`: was it an asteroid?

Needs `--peak-epoch-mjd-utc`, the time of a single bright event. Asks IMCCE's SkyBoT for known asteroids, planets and moons within 30″ of your position at that moment, and comets within 10′, because its comet positions can be off by arcminutes.

- `WARN`: at least one known object was there; the metric `objects` lists them with distance and magnitude.
- `PASS`: none found at the predicted positions, or only ones far too faint to affect your survey's data, which the reason names. That needs `--survey`; without it every object counts. Comets always count, because they can suddenly become much brighter than predicted. If a comet is listed far from your position, check where it really was with the JPL tool under [Known issues](#known-issues). An unknown object is still possible.

Use it for transients and flares; it does not apply to a regular variable. It can miss comets and near-Earth asteroids: see [Known issues](#known-issues).

### 6. `SURVEY_MAG_LIMITS`: is the star within the survey's useful range?

Needs `--survey` and a magnitude range in one of the survey's bands. Very bright stars saturate a survey's detectors; very faint ones are too noisy. Default useful ranges, from the VSX guidelines:

| Survey | Bands | Range (mag) |
| --- | --- | --- |
| ASAS-SN | V | 10 to 16.5 |
| ATLAS | c, o | 11 to 18 |
| ZTF | g, r | 13 to 21 |
| TESS | TESS | 2 to 15 |

`WARN` if any part of your magnitude range falls outside. No conversion between bands is attempted: magnitudes in another band give `NOT_CHECKED`.

**A `PASS` may cover only the mean magnitude.** If you give `--mean-mag` and `--mean-band` without an amplitude in the same band, only the mean is compared with the range. The check can still say `PASS`, and its reason, in the terminal summary and the JSON report, says that only the mean was checked. A star whose mean is inside the range can still go outside it at its brightest or faintest, so check that yourself, or add `--amplitude-mag` and `--amplitude-band` in the same band as the mean.

### 7. `COMPLETENESS`: does the submission have what VSX asks for?

Compares your input with the requirements profile:

- Always: `--variability-type`, a magnitude range, and `--variability-kind`.
- For a periodic star: `--period-days` and `--ephemeris-epoch-hjd-utc`.
- For survey data: `--survey-id`, `--references`, and among the references the papers the survey asks to be cited (for example Masci et al. 2019 or Bellm et al. 2019 for ZTF).

With `--lightcurve-csv`, it also checks that the light curve has at least 30 data points. `WARN` lists what is missing in `missing_fields`; this check never fails. Every finding also lists what the tool cannot check (`unchecked_requirements`): light-curve plots, the literature beyond VSX, and your variability type against the VSX type list.

## Quirks and assumptions

Real data is incomplete and sometimes wrong. This is how the tool handles that in general, and what is left to you.

**The general rule:** the tool never guesses. Missing data is reported as missing, never as a pass, and the reason says what was assumed.

| Situation | What the tool does | What you should do |
| --- | --- | --- |
| No epoch given for your position | Assumes J2000 | Give `--coord-epoch-mjd-utc` if you measured it on recent images: a fast star will have moved |
| Your star is not in Gaia (common for very bright stars) | Searches VSX around your position; does not judge blending | Judge blending yourself |
| Gaia has no proper motion for the star | Uses Gaia's position as it is, and names the star if it is just outside the 2″ limit | Check that it is your star |
| VSX's position for a very fast star is off, or a fast star has no Gaia match at your position | Gives `WARN` instead of `FAIL` for an entry 2″ to 16″ away, even if it is your star | Compare your star with the entry named |
| Two stars are too close to tell apart | Reports `AMBIGUOUS` instead of choosing | Decide which one you observed |
| Several VSX entries are near your position | Names every one within 2″; further out, only the nearest. The period comparison uses the nearest | Compare your star with each one named |
| A catalog value is missing | Treats it as unknown, never as zero | Read the reason |
| Another catalog gives a type or period | Quotes it without checking it | Compare with your own data: automatic classifications can be badly wrong |
| Your period is close to both the VSX period and an alias of it | Passes only if it is clearly nearer the VSX period; otherwise `MANUAL_REVIEW` | Give all the reliable digits, above all for periods under about 3.5 hours |
| Neighbours near the edge of the survey's radius | Counts every Gaia star inside fully and none outside, in Gaia's G brightness. Neighbours outside the survey's aperture can only cause a `WARN` | Treat the ratio as an estimate; with a wide radius, expect warnings in crowded fields |
| The object is a galaxy, quasar or nebula, not a star | Does not notice: no check asks what kind of object it is. A galaxy that is in no variable-star catalog can pass every catalog check | Look at a sky image of the position, for example in Aladin, and look the object up in SIMBAD or NED |
| A solar-system object too faint for your survey | Lists it without a warning, but only if you give `--survey`; comets always count | Give `--survey` |
| A service fails or sends an unreadable answer | Tries the next mirror, then gives a slow one a second, longer try (up to 4 minutes in all), then uses an older cached answer, then reports `NOT_CHECKED` | Try again later |
| The daily request limit is used up | Reports `RATE_LIMITED`; a new star takes about three of VizieR's 100 requests a day | Continue the next day (UTC) |

### Known issues

This can hide a real problem behind a normal-looking result:

| Issue | Effect | What to do |
| --- | --- | --- |
| VizieR's copy of VSX is normally a few weeks behind the live index ([AAVSO forum, February 2025](https://forums.aavso.org/t/vsx-in-simbad-vizier-database/1891)). On 2026-12-31 it was over two months old (dated 2026-10-18), possibly because of the CDS outage | `VSX_CROSSMATCH` can say `PASS` for a star added to VSX since then. The reason names the copy's date | Search the [live VSX](https://vsx.aavso.org) for your position before you submit |
| Minor-planet positions can be off, for a few comets by more than the 10′ searched, and are calculated for the centre of the Earth | `SSO_SKYBOT` can say `PASS` although a comet, or an asteroid passing close to Earth, was there | For a sudden brightening, also use JPL's [Small-Body Identification Tool](https://ssd.jpl.nasa.gov/tools/sb_ident.html) for your site and time |

## What to give

| Input | Flag | Used by |
| --- | --- | --- |
| Position (required) | `--ra`, `--dec` | all |
| Position epoch | `--coord-epoch-mjd-utc` | finding the target |
| Survey, or your own blending radius | `--survey`, or `--radius-arcsec` | 3, 6, 7 |
| Magnitude range (one form) | `--max-mag --min-mag --range-band`, or `--mean-mag --mean-band --amplitude-mag --amplitude-band` | 3 (amplitude), 6, 7 |
| Period and epoch | `--period-days`, `--ephemeris-epoch-hjd-utc` | 4, 7 |
| Time of a single bright event | `--peak-epoch-mjd-utc` | 5 |
| Type and kind | `--variability-type`, `--variability-kind` | 7 |
| Survey ID and references | `--survey-id`, `--references` | 7 |
| Light curve | `--lightcurve-csv` | 7 |
| Gaia release (default DR3; DR4 experimental) | `--gaia-release` | 1, 2, 3 |

Times have fixed scales so that nothing is converted silently: `--coord-epoch-mjd-utc` and `--peak-epoch-mjd-utc` are Modified Julian Dates (UTC); `--ephemeris-epoch-hjd-utc` is a full Heliocentric Julian Date (UTC), as VSX expects. A value that cannot be right, such as a full Julian Date or a year given as an MJD, is refused with an explanation. `varstar-preflight --help` lists every flag.

Run options: `--json PATH` also writes the full report as JSON; `--full-citations` prints the data providers' full acknowledgments and references, which you need if you publish or share the results, instead of the short credits; `-v` (or `-vv`) logs more to stderr; `--offline` is the default and uses only the cache. The exit code tells scripts the overall result (README, [Reading a report](../README.md#reading-a-report)).

### Using TESS data

TESS files give times as BTJD, a shortened date corrected to the centre of the Solar System. The tool refuses BTJD values and does not convert them for you:

| For | Convert with |
| --- | --- |
| `--peak-epoch-mjd-utc`, and `time_mjd_utc` in the light curve | MJD = BTJD + 56999.5 |
| `--ephemeris-epoch-hjd-utc`, and the epoch you submit to VSX | HJD = BTJD + 2457000 - 0.0008 |

The first can differ from the observed time by up to about 10 minutes. That is fine for counting data points, and nearly always for the minor-planet check; an asteroid passing close to Earth can move noticeably in that time. The second is good to a few seconds.

## Configuration

Every threshold above is a setting. Put the ones you want to change in a TOML file and pass it with `--config my.toml` (`audit(config=...)` in Python). [`default_config.toml`](../src/varstar_preflight/default_config.toml) lists every key with its default and the reason for it. Each report records the configuration it used (`config_hash`) and the thresholds each finding applied, so results stay explainable.
