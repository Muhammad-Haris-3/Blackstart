# Blackstart

**Project blueprint — data analyst centerpiece**
Sources: ORNL EAGLE-I · EIA-861 · Census SAIPE/PEP · USDA ERS · NOAA Storm Events
Compiled 2026-09-02. Every figure below was measured before the project starts.

---

After a storm, the harm is not the outage. It is the **duration**. Three hours
is an inconvenience. Three days empties the fridge of insulin, drains the
oxygen concentrator battery, and costs a shift worker two days' pay.

Utilities report their own reliability to the federal government, and the
standard they report under permits them to **exclude the days the harm
happens**. There is no independent national measurement of how long restoration
actually takes, or for whom.

**Blackstart asks whether restoration time differs by income for people hit by
the same storm.**

Falsifiable. Could return null. Could return *unanswerable*, which is a
different result and is written into the design as an acceptable outcome.

---

## The measured hook

ORNL's EAGLE-I archive records customers without power for every US county at
15-minute resolution, 2014–2025 — about 11.6 GB, roughly a quarter of a billion
observations. It is the only dataset of its kind.

It is assembled by **scraping utilities' public outage maps**.

So a utility that does not publish an outage map produces no outages. Not
"zero customers out" — no row at all. The file is sparse: a row exists only
when someone was out. Absence therefore carries two incompatible meanings that
the data cannot separate:

> **(a)** nobody in that county was without power, or
> **(b)** nobody was watching that county.

Every question this project wants to ask depends on telling (a) from (b).

**Measured, on 2014–2017 (43,013,005 observations, four of the twelve years):**

| | |
|---|---|
| Counties in the Census universe | 3,144 |
| Counties that ever appear in the outage record | 2,880 |
| **Counties that never appear at all** | **264 (8.4%)** |
| People living in them | **8,305,951** |
| 15-minute ticks where *no county in America* reported | 1,278 (1.15% of the timeline) |
| Longest single national blind spot | **24.5 hours**, 2015-01-06 22:45 → 2015-01-07 23:15 |

The publisher's own figures, for the five years it publishes them (2018–2022):

| | 2022 |
|---|---|
| National coverage, best case | 92.3% |
| National coverage, worst case | 89.0% |
| **US electricity customers invisible** | **12.3 million (best case) to 17.4 million (worst)** |
| Nebraska — the only 100% publicly-owned power state in America | **48.0%** |
| Kansas | 59.0% |
| Tennessee | 75.0% |

Nebraska's covered-customer count does not move by a single meter across the
year: min 496,518, max 496,518, of 1,034,499. That is not a scraper flickering.
That is a fixed set of utilities that never report at all.

---

## 01 · What I tested, and what failed

The tempting pitch is *"the poorest counties are invisible in the outage data,
so nobody can see how long they wait."* That was checked on real data before
being recommended. **It is not true**, and the project has to be built around
the version that is.

Never-observed counties versus observed counties, 2014–2017:

| Characteristic | Observed (median) | Never observed (median) | p |
|---|---|---|---|
| Median household income | $60,807 | $61,013 | 0.48 |
| Poverty rate | 13.7% | 12.8% | 0.032 |
| Rural-urban continuum code | 6 | **9** | 1.7e-41 |
| Population | 28,356 | **7,254** | 2.7e-43 |
| **Non-IOU share of utilities** | 0.70 | **1.00** | 1.1e-61 |

The invisible counties are **not poorer**. If anything they are marginally
richer and marginally less poor, and neither difference is large. They are
**small, rural, and served entirely by cooperatives and municipal utilities.**

The typical never-observed county has a non-IOU utility share of **1.00** — every
utility serving it is a co-op or a municipal. Not most. All.

Logistic regression of *"does this county ever appear in the outage record"*
(n = 3,121, pseudo-R² = 0.289):

| Term | Odds ratio | 95% CI | p |
|---|---|---|---|
| log₁₀ population | 2.854 | [1.976, 4.123] | 2.3e-08 |
| Median income (per $1,000) | 0.978 | [0.967, 0.989] | 1.4e-04 |
| Rural-urban continuum code | 0.831 | [0.759, 0.909] | 5.8e-05 |
| **Non-IOU share of utilities** | **0.003** | **[0.001, 0.007]** | **2.5e-35** |

A county served entirely by cooperatives and municipals has roughly **three
tenths of one percent** the odds of appearing in the national outage record as
an otherwise identical county served entirely by investor-owned utilities.

Note the direction of the income term: conditional on size, rurality and
ownership, *richer* counties are very slightly **less** likely to be observed.
The naive equity story does not merely fail to hold — where it moves at all, it
moves the wrong way.

### Why that is good news and bad news

**Good:** the missingness is not driven by the variable the eventual claim
rests on. Income is close to orthogonal to being seen at all. An income effect
estimated inside the observed sample is not mechanically manufactured by the
sampling.

**Bad:** the observed sample is the investor-owned, more urban half of America.
Any result generalises to *IOU-served counties*, and saying otherwise would be
a lie. That restriction goes in the headline, not the appendix.

---

## 02 · The mechanism reproduces someone else's number

The ownership variable is built from EIA-861 — a different agency, a different
collection process, a mandatory annual filing rather than a scrape. It was
never fitted to anything ORNL published.

Correlated against ORNL's own published state-level coverage for 2022:

| | n | Pearson r | Spearman ρ | p |
|---|---|---|---|---|
| Coverage vs non-IOU share of utilities | 50 states | −0.685 | **−0.785** | 1.5e-11 |
| Coverage vs cooperative share | 50 states | −0.356 | −0.514 | 1.3e-04 |

An independently constructed variable explains about **62% of the rank variance
in the publisher's own coverage figure.** The mechanism is not a hypothesis any
more. It is measured, and it replicates out of source.

---

## 03 · What the publisher already says, and what it cannot

Checked before claiming novelty, because the credibility of the whole project
depends on not overclaiming here.

**ORNL does publish coverage.** `coverage_history.csv` gives customer-weighted
coverage per state per year, and `DQI.csv` gives a data quality index per FEMA
region per year. Both are real, both are useful, and this project uses them as
validation targets rather than pretending they do not exist.

**What they do not give:**

1. **Any county-level figure.** A state at 92% does not say which 8% is dark.
   An equity comparison happens between counties, so a state-level number
   cannot support or refute one.
2. **Coverage for seven of the twelve archive years.** Published: 2018–2022.
   Unpublished: **2014, 2015, 2016, 2017, 2023, 2024, 2025** — 58% of the panel,
   including every year since the last release.
3. **Any accounting of time.** Coverage is reported as a customer fraction.
   The 1,278 ticks where nothing was recorded anywhere do not appear in it.

Those three gaps are the project's actual contribution, and they are narrower
than the pitch I would have written without looking.

---

## 04 · Three structural breaks found while building the join

None of these are noise. Each one silently deletes real places if the join is
written the obvious way.

**Connecticut abolished its counties.** In 2022 the state replaced eight
counties with nine Council of Governments planning regions carrying new FIPS
codes (09110–09190). Census PEP 2023 uses the new regions. EAGLE-I 2014 uses
the old counties (09001–09015). EIA-861 2023 still files under the old county
*names*. A naive FIPS join drops the entire state — 3.6 million people — and
does so without an error.

**Alaska keeps re-cutting its census areas.** EIA-861 2023 still reports
service territory for `Valdez Cordova`, `Wrangell Petersburg`,
`Prince of Wales Ketchikan` and `Skagway Hoonah Angoon` — geographies that have
been split or renamed. One EIA row names the county `Not Applicable`.

**The county universe is not stable over a twelve-year panel.** These are being
handled by an explicit, sourced crosswalk with recorded provenance, not by
fuzzy matching. Fuzzy-matching a geography change produces a number, and the
number is wrong.

Current EIA-861 county-name resolution: **11,746 of 11,782 rows (99.69%)**. The
36 failures are exactly the two classes above, and they are counted rather than
dropped.

---

## 05 · The plan

**M0 — the coverage gate.** *(this document's figures, re-measured on all
twelve years)* Does the missingness model hold across the full archive? Build
the county coverage panel, the legacy-geography crosswalk, and the bounds.
**Gate: if absence is strongly predicted by income after conditioning, the
project publishes bounds and no point estimate.** Written down before the
restoration data is touched.

**M1 — construct the events.** There is no "outage" in this data, only a
counter. Segment the 15-minute series into events (baseline, threshold,
persistence), define restoration as time from peak to X% recovery, and show
every downstream result survives the segmentation choices. The choices are
pre-registered; the sensitivity analysis is a deliverable, not an appendix.

**M2 — the storm join.** NOAA Storm Events gives points and paths; EAGLE-I
gives county-hours. There is no key. Fuzzy spatiotemporal matching with a
tolerance window fixed in advance, plus objective severity from reanalysis
weather so the analysis does not depend on self-reported storm intensity.

**M3 — survival analysis.** Time-to-restoration with interval censoring (the
grid is 15 minutes), competing risks (recovered vs. rolled into a second
storm), shared frailty by utility, and the proportional-hazards assumption
tested rather than assumed.

**M4 — the causal comparison.** Counties hit by the *same* storm episode, same
measured wind band, same ownership class, differing in income, with
storm-episode fixed effects. Placebo windows, negative-control outcomes, and
sensitivity to unobserved confounding. Then the reconstructed SAIDI against
EIA-861's self-reported SAIDI, with and without major event days.

---

## 06 · What would make this fail

Written now, so it cannot be revised into something that passed.

- **The bounds are too wide.** If inverse-probability weighting and worst-case
  bounds cannot separate income quartiles, the answer is *"public data cannot
  answer this question, and here is the proof."* That is publishable and it is
  the honest result.
- **The event segmentation drives the finding.** If the restoration-time
  difference flips sign under a defensible alternative threshold, there is no
  finding.
- **The storm join is too loose.** If results depend on the tolerance window,
  the join is measuring coincidence.
- **The IOU restriction eats the question.** If the observed sample has too
  little income variation once ownership is conditioned on, the comparison
  cannot be made and the project says so.

The pre-registration fixing these thresholds is committed before any
restoration time is computed.

---

## Reproducing the figures above

```bash
python ingest/download.py          # 11.6 GB, md5-verified against Figshare
python ingest/covariates.py        # Census, USDA, EIA-861
python ingest/build_store.py       # CSV -> DuckDB, schema checks
python analysis/coverage.py        # every number in sections 01-04
```

All figures in this document come from `analysis/coverage_results.json`,
`ingest/store_audit.json` and `ingest/covariate_audit.json`, regenerated from
raw sources by the four commands above.
