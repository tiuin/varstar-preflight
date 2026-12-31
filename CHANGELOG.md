# Changelog

What you need to know when you update, newest first. The [releases page](https://github.com/tiuin/varstar-preflight/releases) has the full notes for each version, and the [installation page](docs/install.md#updating) explains how to update.

## 1.2.0 (2026-12-31)

**Know this:** VizieR's copy of VSX is normally a few weeks behind the live index. On 2026-12-31 it was over two months old (dated 2026-10-18), possibly because of the CDS outage. A star added to VSX since then can get a wrong `PASS`, so search the [live VSX](https://vsx.aavso.org) before you submit.

**Results that can differ from 1.1.0**
- **Blending:** only neighbors inside the survey's own aperture can cause a `FAIL`; farther ones give `WARN` at most.
- **Minor planets:** comets are searched for out to 10′. A few can still be missed.
- **Known variables:** entries that ATLAS itself calls dubious are named, but no longer cause a `WARN`.

**New**
- The terminal report ends with short data credits. If you publish results, `--full-citations` prints the full ones.

## 1.1.0 (2026-12-30)

**Results that can differ from 1.0.1**
- **Period aliases:** a correct period shorter than about 3.5 hours no longer always gets `MANUAL_REVIEW`. Give all its reliable digits.
- **Minor planets:** with `--survey` given, asteroids too faint for that survey no longer cause a `WARN`.
- **VSX:** every entry within 2″ is named, not only the nearest.

## 1.0.1 (2026-12-29)

**Run periodic candidates checked with 1.0.0 again:** the period check could miss some aliases, so a `PASS` may now be `MANUAL_REVIEW`.

## 1.0.0 (2026-12-23)

First release.
