# Live tests against known variable stars

Real stars that varstar-preflight has been run against by hand, what each one was meant to test, and what happened (BACKLOG TP-62).

These runs are not part of CI. They need the live services, and the answers can change when a catalog is updated. The automatic tests are described in [TESTING.md](../TESTING.md).

**What this file leaves out:** catalog data. Results are in our own words ("half period caught"), with no periods, identifiers or magnitudes copied from a catalog (AGENTS.md, Data Licensing). Positions and periods under [Inputs](#inputs) are what the tester typed in.

## Plan

**Target:** about 210 tests, chosen to cover different situations. A large sample is used only where a rate is measured (missed duplicates, false alarms). For everything else a few well-chosen cases show whether the tool copes with that kind of object.

| Group | Tests | What it tests |
|-------|-------|---------------|
| **Variable stars** | **100** | |
| Known variables of many types | 50 | Missed duplicates |
| Double stars, under 1″ to about 10″ apart | 8 | Wrong star chosen, `AMBIGUOUS`, naming every VSX match |
| Triple and multiple stars | 4 | The same, with more than one wrong choice |
| Crowded fields and star clusters | 8 | Wrong star chosen, blending |
| Fast movers, or no Gaia proper motion | 15 | Position handling |
| Wrong periods given on purpose | 15 | `PERIOD_ALIAS` |
| **Ordinary stars** | **58** | |
| Random stars, magnitude 13 to 16 | 50 | The false-alarm rate |
| Faint stars beside a very bright one | 5 | Glare and image artefacts can fake variability |
| White dwarfs and brown dwarfs | 3 | Very blue, very red and faint stars |
| **Solar-system objects** | **17** | `SSO_SKYBOT` |
| Asteroids | 8 | Bright, faint, near-Earth, and positions where nothing should be found |
| Comets | 5 | Found, named properly, and counted whatever their predicted magnitude |
| Planets and moons | 4 | Slow, distant planets can look like stars; many moons have no predicted magnitude |
| **Other objects** | **38** | |
| Quasars and active galaxies | 10 | They vary and look like stars |
| Normal galaxies | 10 | Gaia may have no entry, or several, for a fuzzy object |
| Supernovae | 5 | A new light in or near a galaxy |
| Gravitational lenses | 4 | Two lensed quasars (several images of one object, close together) and two microlensing events (a star brightened once by a mass passing in front) |
| Pulsars | 3 | Rarely visible in ordinary light |
| Stars with transiting planets | 3 | Shallow, regular dips that look like an eclipsing binary |
| Nebulae | 3 | Not stars, but can have a star-like core |

**Double and triple stars** here are those seen as separate stars. Eclipsing and other very close pairs count as known variables. The 12 tests include pairs where only one star varies, and pairs that Gaia sees as one star. They check these assumptions:

- The star nearest to the given position is the target, unless a second one is also within 1″ of that position: then the tool says `AMBIGUOUS` and does not choose.
- A pair that Gaia sees as one star is treated as one star.
- The verdict and the VSX period come from the nearest VSX entry, even if the other star is the variable one.

A black hole itself cannot be seen or tested; its effects can. Cyg X-1 (a star orbiting one) is in round 2, and quasars and gravitational lenses are listed above.

**What the tool cannot tell:** no check asks whether the object is a star. A quasar, galaxy or supernova missing from VSX and the other catalogs may pass every catalog check. These tests show how often that happens. SIMBAD (BACKLOG TP-45) would help. Artificial satellites and image artefacts are not in any catalog the tool reads, so it cannot recognise them.

**Progress:** complete. 320 tests run by 2027-01-01: every group in the table above, and all five orders below.

**Next: realistic use.** The groups above cover nearly every kind of object, but mostly famous stars, and random stars of one brightness range as candidates from one survey. The next groups test the tool the way people will use it. More famous variables, galaxies, quasars, pulsars, planets or nebulae would mostly repeat what is known.

| Order | Group | Tests | Why it is worth testing |
|-------|-------|-------|-------------------------|
| 1 (done) | Complete submissions: every field, references and a light curve | 5 | The checks were mostly tested one at a time. A user fills in everything at once, so this shows whether a good submission comes out clean and an incomplete one names exactly what is missing |
| 2 (done) | Typical user mistakes: wrong units, wrong date format, forgotten minus sign | 15 | New users will make them. The tool should stop or make the problem obvious; a confident wrong answer would be worse than none |
| 3 (done) | Awkward positions: both sides of RA 0h, the south celestial pole, the Galactic center, a fast star at today's position | 7 | Classic places for errors in sky calculations. Only the north pole has been tried |
| 4 (done) | Little-known variables chosen at random, with position and period from another catalog than VSX | 50 | The known variables so far were hand-picked, with good data. Old entries with poor positions are where a duplicate could be missed or a correct period questioned. No miss in 50 means a true rate below about 6% |
| 5 (done) | Faint ordinary stars as ZTF, ATLAS and TESS candidates, chosen as described below | 30 | The random stars so far were magnitude 13 to 16 and tested as ASAS-SN. Many new discoveries are fainter and come from the other surveys, whose blending radii differ |

Orders 1 to 3 come first: they need few requests and cover what a new user meets first. Order 4 has the best chance of finding a missed duplicate. Together they need about 300 VizieR requests, 3 to 4 days at the default limit.

**How the faint stars (order 5) are chosen:** at random, by rules fixed before looking at any star.

| Survey | Stars | Gaia G magnitude | Declination | What it mainly tests |
|--------|-------|------------------|-------------|----------------------|
| ZTF | 14 | 16 to 20.5 | north of −30° | Faint stars, and the narrow blending radius |
| ATLAS | 10 | 15 to 17.5 | north of −50° | A middle-sized blending radius, near the survey's faint limit |
| TESS | 6 | 12 to 14.5 | whole sky | The very wide blending radius |

- **Position:** random points on the sky, half of them within 15° of the plane of the Milky Way, as crowding matters most.
- **Star:** each point gets its own narrow slice of the magnitude range, so that all magnitudes are covered evenly. The Gaia DR3 star in that slice nearest to the point is taken.
- **Nothing is left out:** stars without a proper motion, with a close neighbor or already known to vary stay in and are noted. Skipping them would make the tool look better than it is. A correct match with a known variable is not a false alarm.
- **Test input:** as for the earlier random stars: an invented period, peak time and small amplitude, and a position up to 1″ off. The magnitude is in the survey's own band, estimated from Gaia's.
- **What it can show:** no wrong VSX `FAIL` in 30 means a true rate probably below about 10% for such stars. There are too few stars per survey for a rate of its own.

**What a clean result means:** if a random sample shows no errors, the true error rate is probably below about 3 divided by the sample size (95% confidence): 12% for 25 stars, 6% for 50. The ordinary stars are a random sample. The variable stars are hand-picked, so for them this is only a rough guide.

**Pace:** a test takes about three VizieR requests and 45 seconds. The default limit of 100 VizieR requests a day allows about 30 tests. Solar-system tests can run on SkyBoT alone, which has its own limit of 50 requests a day. Never raise a service limit just to go faster. Exceptions, for planned test days only (2026-12-30, 2026-12-31 and 2027-01-01): 250 VizieR requests a day, set in a config file outside the repository, with tests about 2 minutes apart (90 to 150 seconds, random). That is within the fixed bounds of SPEC §5.5, and the default for users stays 100.

**Before a release:** run a fixed set of 15 to 20 objects covering the main groups. Repeat the full set only after a major change to the matching or the data sources.

**When a test shows a problem:** record it under [Findings](#findings), add a backlog task, and guard the fix with a synthetic test. If it shows an assumption that can mislead a user, state it in the guide's [Quirks and assumptions](guide.md#quirks-and-assumptions).

## Results

A `FAIL` on `VSX_CROSSMATCH` is the **right** answer for every star in rounds 1 and 2: all are already in VSX.

### Round 1: 2026-12-30, version 1.0.1 (`71ccf9a`), 7 stars

| Star | Type | Why chosen | In VSX found | Other results |
|------|------|------------|--------------|---------------|
| RR Lyr | RRAB | Fairly fast mover | yes | Correct period: `PASS` |
| W UMa | EW | Half the true period given | yes | Half period caught |
| Delta Cep | DCEP | Classic Cepheid | yes | Correct period: `PASS` |
| Algol | EA | Very bright | yes | No Gaia target; correct period: `PASS` |
| Mira | M | Very bright, fast mover | yes | No Gaia target (finding 1); correct period: `PASS` |
| SS Cyg | UGSS | Dwarf nova, no period given | yes | |
| R CrB | RCB | Fading star, no period given | yes | |

### Round 2: 2026-12-30, version 1.0.1 plus TP-61 (`3aba010`), 20 stars

| Star | Type | Why chosen | In VSX found | Other results |
|------|------|------------|--------------|---------------|
| Proxima Cen | UV | Very fast mover, crowded field | yes | Blending: `MANUAL_REVIEW`, some neighbors have no magnitude |
| Barnard's Star | BY | Fastest-moving star | yes | |
| UV Cet | UV | Fast mover in a close pair | yes, as its companion BL Cet | Finding 2 |
| T CrB | NR | Half the true period given | yes | Half period caught |
| AM Her | AM | One-day alias given | yes | Alias caught; too bright for ZTF: `WARN` |
| DQ Her | NA | Double the true period given | yes | Double period caught |
| Eta Car | SDOR | Very bright, in a nebula | yes | Gaia target without proper motion; blending: `MANUAL_REVIEW`; too bright for ASAS-SN: `WARN` |
| Betelgeuse | SRC | Among the brightest stars | yes | No Gaia target; blending: `MANUAL_REVIEW`; correct period: `PASS` |
| Polaris | DCEPS | Next to the celestial pole | yes | No Gaia target; correct period: `PASS` |
| SX Phe | SXPHE | Fast mover, very short period | yes | Correct period: `MANUAL_REVIEW` (finding 3) |
| V838 Mon | LRN | Rare type, nebula | yes | Blending: `PASS` |
| FU Ori | FUOR | Rare type | yes | Blending and minor planets: `PASS` |
| T Tau | INS | Close multiple star | yes | Minor planets: `PASS` |
| Epsilon Aur | EA | 27-year period | yes | Correct period: `PASS` |
| HW Vir | EA | Very short period | yes | Correct period: `MANUAL_REVIEW` (finding 3); blending, minor planets and magnitude limits: `PASS` |
| CY Aqr | SXPHE | One-day alias given | yes | Alias caught; blending and magnitude limits: `PASS` |
| BL Lac | BLLAC | A galaxy, not a star | yes | Blending: `PASS`; too bright for ZTF: `WARN` |
| Boyajian's Star | * | Unusual type | yes | Blending in the wide TESS radius: `FAIL`, as neighbors together outshine it |
| Cyg X-1 | ELL | X-ray binary | yes | Correct period and blending: `PASS`; too bright for ASAS-SN: `WARN` |
| Crab pulsar | PSR | 0.03-second period | yes | VSX gives no period to compare; minor planets: `WARN` (finding 4) |

Cyg X-1 and the Crab pulsar ran with the TP-63 fix already in place; the other 18 ran before it.

### Solar-system tests: 2026-12-30, version 1.0.1 plus TP-64 (`36d0b5d`), 10 tests

Only `SSO_SKYBOT` was run. The positions came from JPL Horizons (geocentric), so SkyBoT was tested against an independent source.

| Object | Peak (MJD UTC) | Survey | Expected | Result |
|--------|----------------|--------|----------|--------|
| Vesta | 59000.5 | ASAS-SN | `WARN` | as expected |
| Asteroid 300000, far too faint | 59000.5 | ASAS-SN | `PASS`, named as too faint | as expected |
| Apophis, near its 2021 flyby | 59280.0 | ZTF | `WARN` | as expected |
| Vesta's position 30 days later | 59030.5 | ASAS-SN | `PASS`, nothing found | as expected |
| Comet 62P, far too faint | 59000.5 | ZTF | `WARN` | as expected |
| Comet NEOWISE (C/2020 F3) | 59045.0 | ASAS-SN | `WARN` | **`PASS`** (finding 5) |
| Uranus | 59100.0 | TESS | `WARN` | as expected, with its moons |
| Neptune | 59100.0 | ASAS-SN | `WARN` | as expected, with its moons |
| Himalia, moon of Jupiter | 59000.5 | ASAS-SN | `WARN` | as expected |
| Valetudo, moon without a magnitude | 59000.5 | ZTF | `WARN` | as expected |

### Ordinary stars: 2026-12-30, version 1.1.0, 25 stars

A random sample from Gaia DR3 (magnitude 13 to 16, with proper motion). Each was given an invented period, peak time and small amplitude, as an ASAS-SN candidate. The position given was up to 1″ off. Stars 1 to 5 were the pilot.

| Check | Result |
|-------|--------|
| VSX and the other catalogs | No false match among 23 stars. The other two matched rightly: Gaia lists both as variable, and both are in VSX |
| Target | 24 right. For one, two Gaia stars lie within 1″ of the position given: `AMBIGUOUS`, as designed |
| `PERIOD_ALIAS`, `SURVEY_MAG_LIMITS` | `PASS` for all |
| `SSO_SKYBOT` | `PASS` for 14; `NOT_CHECKED` for 11, as SkyBoT had a fault for about 25 minutes |
| `PSF_CONTAMINATION` | 15 `FAIL`, 6 `WARN`, 3 `PASS`, 1 `MANUAL_REVIEW` (finding 6) |

### Other objects: 2026-12-30, version 1.1.0, 26 objects

All as ASAS-SN candidates, without period or peak time. Positions came from the NASA/IPAC Extragalactic Database (NED), or from published papers for the microlensing events.

| Object | In VSX found | Other results |
|--------|--------------|---------------|
| Quasars and active galaxies: 3C 273, 3C 279, OJ 287, Mrk 421, Mrk 501, PKS 2155-304, NGC 4151, 3C 454.3, TON 618 | yes, all 9 | All also in another catalog; right Gaia target each time |
| Supernovae: SN 1987A, SN 2011fe, SN 2014J, SN 2018cow, SN 2023ixf | yes, all 5 | One clear Gaia target only for SN 2014J, and that has no proper motion |
| Microlensing: Gaia16aye, OGLE-2011-BLG-0462 | yes, both | VSX flags the first as constant or non-existing, and the report says so |
| Galaxies M87, M32, M51, M105, NGC 4889, IC 1101 | no | No single Gaia target: `MANUAL_REVIEW` |
| Galaxy M104 | no | Gaia target without proper motion, listed as an active galaxy in Gaia's variability tables: `WARN` |
| Galaxy NGC 7331 | no | `WARN` for a supernova near its center |
| Galaxies NGC 1300, M110 | no | `PASS` in every catalog, like an unlisted star (finding 7); blending: `FAIL` |

The two lensed quasars were left for the next day by the daily limit.

### Wrong periods: 2026-12-30, version 1.1.0, 15 tests

Run from the cache, on stars from rounds 1 and 2. All 15 as expected.

| Period given | Tests | Result |
|--------------|-------|--------|
| Half the true period | 5 | `MANUAL_REVIEW` for all |
| Twice the true period | 3 | `MANUAL_REVIEW` for all |
| One-day alias of the true period | 3 | `MANUAL_REVIEW` for all |
| One-month alias of the true period | 1 | `MANUAL_REVIEW` |
| Exactly one day or one month, unrelated to the star | 2 | `WARN` for both |
| Unrelated to the true period, and to a day or month | 1 | `PASS`: a wrong period that is not an alias is not caught |

### More solar-system tests: 2026-12-30, version 1.1.0, 7 tests

As before, only `SSO_SKYBOT`, with positions from JPL Horizons.

| Object | Expected | Result |
|--------|----------|--------|
| Ceres | `WARN` | as expected |
| Eros, near Earth | `WARN` | as expected |
| Florence, during its 2017 flyby | `WARN` | as expected |
| Juno's position 10 days later | `PASS`, nothing found | as expected |
| Comet 29P | `WARN` | as expected |
| Comet C/2017 K2 | `WARN` | **`PASS`** (finding 8); `WARN` since TP-68 |
| Comet 46P, at its 2018 close approach | `WARN` | **`PASS`** (finding 8), still so after TP-68 |

### Night run: 2026-12-31, version 1.1.0 plus TP-67 (`30ba2bc`), 84 objects

Positions came from name lookups at MAST, and from Gaia DR3 for the random stars and the stars beside bright ones.

| Group | Objects | In VSX found |
|-------|---------|--------------|
| Known variables | U Gem, Z Cam, RW Aur, RZ Cas, AI Vel, W Vir, RV Tau, R Sct, Gamma Cas, P Cyg, Z And, RS CVn, BY Dra, Alpha-2 CVn, GK Per, RS Oph, V1500 Cyg | yes, all 17 |
| Double and triple stars | EQ Peg, FL Vir, GX And, FK Aqr, AT Mic, V1054 Oph, CM Dra, YY Gem, TY CrA | yes, all 9 |
| | DO Cep, DY Eri, Alpha Cen B | `WARN` for all 3 (finding 9) |
| Crowded fields | V404 Cyg, V4641 Sgr, HV 2112, HV 883, V1016 Ori, BM Ori, FG Sge, V1309 Sco | yes, all 8 |
| Fast movers | CN Leo, Lalande 21185, FI Vir, V1216 Sgr, HH And, VZ Pic, AD Leo, EV Lac, YZ CMi, V2306 Oph, TRAPPIST-1 | yes, all 11 |
| | Teegarden's Star, Van Maanen 2 | no VSX entry nearby |
| Lensed quasars | Q0957+561 | yes |
| | Einstein Cross | no VSX entry nearby; `WARN` from another catalog |
| Pulsars | Vela | yes |
| | Geminga | `WARN` for an entry nearby; no Gaia target |
| Stars with transiting planets | HD 209458, HD 189733, WASP-12 | yes, all 3 |
| Nebulae | Ring Nebula, Cat's Eye Nebula | yes, both |
| | Helix Nebula | no VSX entry nearby; `PASS` in every catalog (finding 7) |
| White and brown dwarfs, not known to vary | G191-B2B, GD 153, LP 944-20 | no, rightly |
| Faint stars beside a very bright one | beside Vega, Regulus, Fomalhaut and Deneb | no, rightly |
| Random ordinary stars | 17, chosen and run like the first 25 | see below |

GK Per's correct period got a `WARN` from `PERIOD_ALIAS`, rightly: it is very close to two sidereal days.

**The 17 random stars:**

| Check | Result |
|-------|--------|
| VSX | No false `FAIL`. 14 `PASS`. One star is in VSX: `FAIL`. One has a different variable 2.6″ away: `WARN`. One could not be told from a second Gaia star within 1″: `MANUAL_REVIEW` |
| Other catalogs | 15 `PASS`. `WARN` for the star that is in VSX, and for one with two "dubious" ATLAS entries nearby (finding 10) |
| `PERIOD_ALIAS`, `SURVEY_MAG_LIMITS` | `PASS` for all |
| `SSO_SKYBOT` | `PASS` for 11; `NOT_CHECKED` for 6, as SkyBoT had a fault |
| `PSF_CONTAMINATION` | 5 `FAIL`, 6 `WARN`, 3 `PASS`, 3 `MANUAL_REVIEW` |

Over both samples, none of 42 random stars got a wrong VSX `FAIL`, so the true rate is probably below about 7%.

### Leftovers of the night run: 2026-12-31, version 1.2.0 (the last 6 with TP-75 added), 19 objects

| Object | In VSX found | Other results |
|--------|--------------|---------------|
| CF UMa, a very fast mover | yes | |
| Epsilon Eri | yes | |
| Beta Lyr, VV Cep, DY Peg, U Mon, MV Lyr | yes, all 5 | Correct period: `PASS` |
| Chi Cyg | yes | Correct period: `PASS`; other catalogs `NOT_CHECKED`, as the mirror's answer lacked a table |
| SU UMa, ZZ Cet | yes, both | Period: `MANUAL_REVIEW`, rightly: they were given with only 4 and 3 digits, too few to tell them from a one-month alias |
| Faint star beside Capella | no, rightly | `PASS` in every catalog |
| 8 random ordinary stars | no, rightly | `PASS` in the other catalogs, and for period, minor planets and magnitude limits; blending: 2 `FAIL`, 5 `WARN`, 1 `PASS` |

That completes the random sample. None of 50 stars got a wrong VSX `FAIL`, so the true rate is probably below about 6%.

### User mistakes, offline part: 2026-12-31, version 1.2.0, 12 tests

These need no catalog, or only cached answers. The three that need the services are in the next section.

| Mistake | Result |
|---------|--------|
| RA in sexagesimal degrees | Stopped; the message explains that RA is read as hours |
| Comma as the decimal sign | Stopped |
| Spaces in the position, without quotes | Stopped, but the message only says "unrecognized arguments" |
| Brightest and faintest magnitude swapped | Stopped, with the reason |
| MJD given as the ephemeris epoch | Stopped; the message asks for the full HJD |
| Light curve with a JD column, or JD values in the MJD column | Stopped, with the line number (2 tests) |
| Survey name in lower case | Stopped; the message lists the valid names |
| Periodic star without a period | `COMPLETENESS` names what is missing |
| Full JD given as the peak time | **Accepted** (finding 13) |
| A year given as the position's epoch | **Accepted** (finding 13) |
| Period in hours instead of days | **`PASS`** from `PERIOD_ALIAS` (finding 14) |

### Realistic use, online part: 2026-12-31, version 1.2.0 plus TP-75, 15 tests

The expected results were written down before the run. All 15 as expected.

| Test | Result |
|------|--------|
| **Complete submissions** | |
| ASAS-SN, periodic, random star | `PASS` for all seven checks |
| ZTF, not periodic, random star | `PASS` for six; `PERIOD_ALIAS` is `NOT_CHECKED`, and so is the overall verdict (finding 16) |
| ASAS-SN, HW Vir | `FAIL`: already in VSX; nothing missing |
| TESS, random star | Only a blending `WARN`, in the wide TESS radius |
| Own observations, without an epoch and with 12 data points | `COMPLETENESS` names both, and nothing else |
| **Awkward positions** | |
| WZ Cas and R Cas, just east and west of RA 0h | In VSX: `FAIL` for both |
| Ordinary star less than 2″ from RA 0h | Found in Gaia; no false match |
| BQ Oct, beside the south celestial pole | In VSX: `FAIL` |
| Ordinary star beside the Galactic center | Blending `FAIL`, rightly; `WARN` for a different variable 5″ away |
| Barnard's Star at today's position, with the epoch | In VSX: `FAIL` |
| The same without the epoch | `MANUAL_REVIEW` (finding 15) |
| **User mistakes** | |
| RA in hours typed as degrees; minus sign forgotten; RA and Dec swapped | `MANUAL_REVIEW` for all 3 (finding 15) |

### Little-known variables: 2027-01-01, version 2.0.0, 50 tests

Chosen by rules fixed beforehand: 17 random points on the sky, and around each (within 2.5°) up to two random GCVS entries and one random ZTF or ASAS-SN entry with a period. That gave 34 from the GCVS, 12 from ASAS-SN and 4 from ZTF. Position and period were typed as those catalogs give them. Two entries turned out to be the same star in two catalogs; both were kept.

| Check | Result |
|-------|--------|
| VSX | The right entry was named for all 50: 49 `FAIL`, 1 `WARN`. The `WARN` is for an ASAS-SN position 3″ from the VSX one, just outside the `FAIL` distance |
| Period, 41 with one | `PASS` for all. 36 agree with VSX. For 3 (R Lep, FK Cir, FH Gru) the GCVS and VSX periods differ, and the report says so and asks which is right. For 2 there was no VSX period to compare with |
| Period, 9 without one | `NOT_CHECKED`, as designed |
| Other catalogs | 48 `WARN`, 1 `PASS`, 1 `NOT_CHECKED` (the mirror failed, finding 17) |
| `PSF_CONTAMINATION` | 33 `PASS`, 6 `WARN`, 2 `FAIL`, 9 `MANUAL_REVIEW` |

No duplicate was missed in 50, so the true rate of misses is probably below about 6%. The stars come from 17 small areas, and VSX took many of its entries from these same catalogs, so old positions that VSX has since corrected are tested, but stars VSX never had are not.

### Faint ordinary stars: 2027-01-01, version 2.0.0, 30 tests

Chosen as described in the plan, with the expected results written down first. The right Gaia star was named in all 30.

| Check | Result |
|-------|--------|
| VSX | No wrong `FAIL`. 27 `PASS`. One star is in VSX: `FAIL`. One has a different variable 6″ away: `WARN`. One could not be told from a second Gaia star within 1″: `MANUAL_REVIEW` |
| Other catalogs | 27 `PASS`, 3 `WARN`: the star in VSX, the star with a variable 6″ away, and one that Gaia lists as an active galaxy. VSX does not have that last one |
| `PERIOD_ALIAS`, `SURVEY_MAG_LIMITS` | `PASS` for all |
| `SSO_SKYBOT` | 22 `PASS`; 8 `NOT_CHECKED`, as SkyBoT had a fault twice |
| `COMPLETENESS` | `WARN` for all, as optional fields were left out on purpose |

| Blending | `PASS` | `WARN` | `FAIL` | `MANUAL_REVIEW` |
|----------|--------|--------|--------|-----------------|
| ZTF, 14 | 10 | 3 | 1 | 0 |
| ATLAS, 10 | 8 | 2 | 0 | 0 |
| TESS, 6 | 0 | 2 | 3 | 1 |

A TESS candidate will rarely get a clean blending result: its radius is so wide that other stars nearly always fall inside. One prediction was wrong: a ZTF star away from the Milky Way got a `WARN`, rightly, for a brighter star 3″ away.

With the 50 earlier random stars, none of 80 got a wrong VSX `FAIL`, so the true rate is probably below about 4%.

## Findings

| # | Object | What happened | Status |
|---|------|---------------|--------|
| 1 | Mira | Its Gaia entry has no proper motion, so it lay outside the 2″ match radius and the report did not mention it | Fixed: TP-61 |
| 2 | UV Cet | Both stars of the pair are in VSX and lie within the `FAIL` distance, but the report names only the nearest match. The position given was also nearly 2″ off | Fixed: TP-66. Replayed from the cache, the report names both |
| 3 | SX Phe, HW Vir | A correct period shorter than about 3.5 hours always got `MANUAL_REVIEW`: its one-month alias falls inside the 0.5% tolerance. The report said the alias was "just as close" even though the given period agreed with VSX over a thousand times better | Fixed: TP-63. Replayed from the cache, both now `PASS`, and no other star changed |
| 4 | Crab pulsar | The minor-planet check gave a `WARN` for a real asteroid near the position at the made-up peak time, although it was far too faint to affect survey photometry. At the time every object SkyBoT returned counted | Fixed: TP-64. Replayed from the cache, it now gives `PASS` and names the asteroid |
| 5 | Comet NEOWISE | SkyBoT placed it about 6 arcminutes from JPL's position, outside the search radius, so the check said `PASS` | Limit of the service: documented for users (TP-65) |
| 6 | Ordinary stars | 15 of 25 random stars got a blending `FAIL` at ASAS-SN's 30″ radius, so the verdict said little about any one star | Fixed: TP-67. Replayed from the cache, 8 get `FAIL` and the other 7 `WARN`; no star lost its warning |
| 7 | NGC 1300, M110 | A galaxy that Gaia sees as one clear source passes every catalog check, and nothing says it is not a star | Limit of the tool: documented for users in the guide and README. A SIMBAD check (TP-45) would help. The Helix Nebula later did the same |
| 8 | Comets K2 and 46P | SkyBoT placed them about 1′ and over 10′ from JPL's positions, outside the 30″ search radius | Fixed as far as possible: TP-68 searches 10′ for comets. K2 and NEOWISE now get `WARN`; 46P is still missed. Documented for users |
| 9 | DO Cep, DY Eri, Alpha Cen B | `WARN`, not `FAIL`: the nearest VSX entries lie about 5″, 4″ and 10″ away. DY Eri's is its own entry, off the star's path; the other two have no Gaia target | Working as designed: the report warns about an entry nearby. Documented for users |
| 10 | Random star | `WARN` from two ATLAS entries that ATLAS itself calls dubious, 11″ away | Fixed: TP-69. Replayed from the cache, it now gives `PASS` and names them |
| 11 | Several | IDIA, the only VizieR mirror still working, sometimes timed out. The checks said `NOT_CHECKED`, and VizieR was rested for 10 minutes | Improved: TP-70 asks the slow mirror once more, with a longer timeout. For one random star this got the answer in the live tests of 2026-12-31 |
| 12 | All | Both working VizieR mirrors served a VSX copy dated 2026-10-18, over two months old, while the README said "a few days" | Outside the tool, whose reports name the copy's date. Documented for users in the guide and README |
| 13 | User mistakes | `--peak-epoch-mjd-utc` accepts a full Julian Date, and `--coord-epoch-mjd-utc` accepts a year such as 2016.0, which is read as a date in 1864. The checks then ran for the wrong date without saying so | Fixed: TP-75. Both are refused, and the message suggests the likely MJD |
| 14 | User mistakes | A period typed in hours is 24 times too long. For a star in VSX, `PERIOD_ALIAS` still says `PASS`, without mentioning that VSX's period is very different | Fixed: TP-75. It now gives `WARN` and asks whether hours were meant; for any other difference, `PASS` names both periods |
| 15 | User mistakes, Barnard's Star | A mistyped position, or a fast star without its epoch, gave `MANUAL_REVIEW`, but the reason only said that Gaia has no star there | Improved: TP-77. The report now says what to check in the position |
| 16 | Complete ZTF submission | A complete submission with nothing wrong shows `NOT_CHECKED` overall, because a star without a period has no period to check | Working as designed; explained in the guide (TP-77) |
| 17 | Several variables | IDIA, the only VizieR mirror still working, sent answers without any table for a short while | Worked as designed: `NOT_CHECKED`, never `PASS`, and VizieR was left alone for a while. The three tests without a VSX answer were run again |

Also seen in round 1: the CfA VizieR mirror once sent an answer the tool could not read. It switched to the IDIA mirror and rested CfA, as designed. Later the same day CfA redirected every request to the same address, and CDS was down, so VSX data came only from IDIA.

## Inputs

Run one star at a time, so the request spacing is respected:

```bash
varstar-preflight --online --ra 19:25:27.91 --dec +42:47:03.7 \
    --variability-type RRAB --variability-kind periodic --period-days 0.5668
```

Positions are J2000. A period marked † is wrong on purpose.

| Star | RA | Dec | Period (d) | Survey | Magnitudes | Peak (MJD UTC) |
|------|----|-----|------------|--------|------------|----------------|
| RR Lyr | 19:25:27.91 | +42:47:03.7 | 0.5668 | | | |
| W UMa | 09:43:45.47 | +55:57:09.1 | 0.166817 † | | | |
| Delta Cep | 22:29:10.27 | +58:24:54.7 | 5.36627 | | | |
| Algol | 03:08:10.13 | +40:57:20.3 | 2.86733 | | | |
| Mira | 02:19:20.79 | -02:58:39.5 | 332 | | | |
| SS Cyg | 21:42:42.80 | +43:35:09.9 | | | | |
| R CrB | 15:48:34.41 | +28:09:24.3 | | | | |
| Proxima Cen | 14:29:42.95 | -62:40:46.2 | | TESS | | |
| Barnard's Star | 17:57:48.50 | +04:41:36.1 | | | | |
| UV Cet | 01:39:01.54 | -17:57:01.8 | | | | 59000.5 |
| T CrB | 15:59:30.16 | +25:55:12.6 | 113.78 † | | V 2.0 to 10.8 | |
| AM Her | 18:16:13.25 | +49:52:04.9 | 0.1141674 † | ZTF | g 12.3 to 15.7 | |
| DQ Her | 18:07:30.26 | +45:51:32.6 | 0.387242 † | | | |
| Eta Car | 10:45:03.55 | -59:41:03.9 | | ASAS-SN | V -0.8 to 7.9 | |
| Betelgeuse | 05:55:10.31 | +07:24:25.4 | 423 | TESS | V 0.0 to 1.6 | |
| Polaris | 02:31:49.09 | +89:15:50.8 | 3.9696 | | V 1.86 to 2.13 | |
| SX Phe | 23:46:32.90 | -41:34:54.8 | 0.05496438 | | | |
| V838 Mon | 07:04:04.82 | -03:50:50.6 | | ATLAS | | |
| FU Ori | 05:45:22.36 | +09:04:12.3 | | ASAS-SN | | 59000.5 |
| T Tau | 04:21:59.43 | +19:32:06.4 | | | | 59000.5 |
| Epsilon Aur | 05:01:58.13 | +43:49:23.9 | 9892 | | | |
| HW Vir | 12:44:20.24 | -08:40:16.8 | 0.11671955 | ASAS-SN | V 10.48 to 11.38 | 59000.5 |
| CY Aqr | 22:37:47.86 | +01:32:03.8 | 0.065017 † | ASAS-SN | V 10.42 to 11.2 | |
| BL Lac | 22:02:43.29 | +42:16:40.0 | | ZTF | g 12.4 to 17.2 | |
| Boyajian's Star | 20:06:15.46 | +44:27:24.8 | | TESS | | |
| Cyg X-1 | 19:58:21.68 | +35:12:05.8 | 5.59983 | ASAS-SN | V 8.72 to 8.93 | |
| Crab pulsar | 05:34:31.97 | +22:00:52.1 | 0.00000039 | ZTF | | 59000.5 |
