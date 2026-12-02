# Blackstart

**The counties missing from America's outage data are not the poor ones. They
are the ones served by cooperatives — and nobody has ever counted them.**

Blackstart reconstructs power-restoration times for every US county from
**249,316,543** fifteen-minute outage observations, and asks whether people hit
by the *same storm* wait longer for their lights depending on where they live.

Before it asks that, it establishes whether the question can honestly be
answered at all.

> ### Status
>
> | Milestone | State |
> |---|---|
> | **M0** — is the silence in the archive ignorable? | **complete**, gate passed |
> | **M1** — construct outage events from a counter | **complete**, 1,241,126 eligible events |
> | **M2** — join outages to the storms that caused them | **complete**, severity panel complete |
> | **M3** — fit the model | **complete — NULL** |
> | Negative control (Amendments 5, 7) | **passed, narrowly** |
> | Robustness, 33 variants (Amendments 6, 8–11) | **passed** — HR 0.912 to 0.984 |
>
> **After the same storm, the poorest counties are not restored measurably
> slower than the richest.** Hazard ratio 0.96, bootstrap interval
> [0.88, 1.04], able to detect a gap as small as 2.7%. The calm-day control
> returns 0.95 [0.898, 1.011] — it includes no difference, so it passes, by
> about one percent. Full account in [`DECISION_MEMO.md`](DECISION_MEMO.md).

---

## Power BI dashboard

The result on one page, built from [`powerbi/prepare.py`](powerbi/prepare.py), which reads the
committed `analysis/` results: after the same storm the poorest counties are not restored measurably
slower than the richest (hazard ratio 0.96, bootstrap interval 0.88 to 1.04), all 33 robustness
variants sit between 0.91 and 0.98, the calm-day control returns 0.95, and the counties missing from
the archive are graded by who owns the wires, not by income. Open
[`powerbi/Blackstart Dashboard.pbix`](powerbi/) in the free Power BI Desktop to explore it.

![Blackstart dashboard](powerbi/blackstart-dashboard.png)

## The problem, in one example

Two counties are hit by the same storm, on the same night, by the same wind.
One has power back in four hours. The other waits three days.

Nobody measures this. Utilities report their own reliability to the federal
government under a standard that lets them **exclude "major event days"** — the
days when almost all of the harm happens. The one dataset that could measure it
independently, ORNL's EAGLE-I archive, is assembled by **scraping utilities'
public outage maps**.

So a utility with no outage map generates no outages. The file is sparse: a row
exists only when someone was out. Absence means either

> **(a)** nobody was without power, or
> **(b)** nobody was watching.

Every analysis published on this dataset reads (b) as (a).

---

## M0 — the coverage gate

Measured on all twelve years. Full record in
[`Blackstart_M0_Summary.md`](Blackstart_M0_Summary.md).

Counties grouped by how much of the 134-month panel they appear in:

| Band | Counties | Population | Median income | Non-IOU share |
|---|---:|---:|---:|---:|
| Never | 44 | 330,783 | $62,950 | **1.00** |
| Under 25% of panel | 51 | 596,047 | $60,328 | **1.00** |
| 25–75% | 370 | 19,194,750 | $60,858 | 0.80 |
| 75–99% | 1,212 | 97,481,067 | $61,275 | 0.67 |
| 99–100% | 1,444 | 212,464,110 | $60,324 | 0.67 |

*(the 3,121 counties with complete covariates; the universe is 3,144, of which
**49 never appear at all**, home to 345,327 people)*

**The income column does not move. The ownership column moves monotonically.**

Coverage in America's only national outage archive is graded by who owns the
wires, and not at all by how rich the county is. A county served entirely by
cooperatives and municipals appears in a given month at **6% the odds** of an
otherwise identical investor-owned county (OR 0.057, CI [0.038, 0.087],
p = 1.5e-41).

**465 counties, home to 20.1 million people, appear in under 75% of the panel.**

### The first thing this did was break its own pitch

The intended headline was *"the poorest counties are invisible."* It is false,
and the pitch had to be rebuilt around the version that is true.

That changes the project rather than ending it: income is orthogonal to being
observed, so an income effect measured inside the observed sample is not
manufactured by the sampling — but the observed sample is the investor-owned,
more urban half of the country, and that restriction belongs in the headline
rather than the appendix.

### The mechanism reproduces a number it was never fitted to

The ownership variable is built from EIA-861, a mandatory annual filing to a
different agency. Against ORNL's own published state coverage for 2022:
**Spearman ρ = −0.785, p = 1.5e-11, n = 50 states.**

---

## M1 — building the unit of analysis

There are no outages in this data, only a counter. Events are constructed, and
the sweep over 27 defensible parameter sets is what makes the project askable:

| | Min | Max | Ratio |
|---|---:|---:|---:|
| **Events counted** | 469,400 | 5,689,892 | **12.12×** |
| **Median restoration from peak** | **1.00 h** | **1.25 h** | **1.25×** |
| Censoring rate | 0.46% | 0.50% | 1.09× |

A twelve-fold swing in how many outages you believe exist moves the typical
duration by 25%. *"Which counties have more outages"* would be unanswerable on
this data. *"Where does restoration take longer"* survives the choices.

**1,241,126 eligible events across 3,020 counties.** Full record in
[`Blackstart_M1_Summary.md`](Blackstart_M1_Summary.md).

---

## M2 — the storm join

**263,118 events matched** to 51,538 NOAA storm episodes at the registered
window. The other 79% are blue-sky outages, which the pre-registration
designates as the negative-control population.

Of those matched events, **196,916 (75.66%) can actually identify the
estimand** — the rest sit in episodes with one county, or with no income
variation, and contribute nothing under episode fixed effects. It takes
**3,050 episodes to reach half the identifying weight**, so no small group of
storms carries the estimate.

---

## The eleven amendments

Each was made because something turned out to be wrong. Full text in
[`PREREGISTRATION.md`](PREREGISTRATION.md).

| # | What changed, and why |
|---|---|
| **1** | The registered monitoring rule **was not measurable** — a county with power all month is byte-identical to one nobody watched. Replaced with bracketing plus a 30-day reappearance test. |
| **2** | The outcome **floors at the grid resolution**: 8.16% of events restore within one 15-minute tick, so they enter the model interval-censored rather than as zeros. |
| **3** | **ERA5 detects storms but cannot rank them.** Against measured gusts r = −0.054, and the relationship inverts at the top end — but it separates storm days from calm ones at AUC 0.949 in January against 0.686 in June. Severity became an ordinal county-relative percentile interacted with storm class. |
| **4** | A 3% bias at 40 replications **evaporated at 200** (−1.00%, 1.42 SE) so the pre-authorised amendment was **not** made — but the intervals under-covered at 91.5%, so the interval now comes from a cluster bootstrap over utilities, gated at ≥94% coverage. |
| **5** | The raw calm-day control showed a **steeper** income gradient than storms (1.67× vs 1.20×). Those are unadjusted medians and falsify nothing; the real test is the primary model fitted to calm days, specified with its decision rule in advance. |
| **6** | lifelines **could not fit 23 of 33** robustness variants (ties, not collinearity). statsmodels fits all 33: HR 0.913–0.980, none reaching 0.90. Left open until Amendment 11 found why. |
| **7** | Calm days have no storm to stratify on, so the control uses **state × day**, fixed before fitting. Result: HR 0.95, bootstrap [0.898, 1.011] — **passes**. The coarser stratum moves the storm estimate to 0.89, so it is a weaker test than a storm-level one. |
| **8** | The robustness clause refitted with the **registered weighted model**, written in before fitting: `fastcox` extended with case weights, gated on reproducing the registered fit. |
| **9** | The gate **passed on the estimate** (0.9600 exactly) **and failed on the interval**, so that interval is never used. Only point estimates decide, plus a bootstrap for any variant at or below 0.90. |
| **10** | One variant came back 0.8973 and **did not reproduce** (0.9647). On the way: a storm's type was picked **at random on ties**. Fixed to alphabetical. |
| **11** | The real cause: the storm-type input is **constant within every storm**, so the model cannot estimate it and the fit could stall. Dropped from the fit; main result unchanged. Re-run: **33 of 33 converge, HR 0.912–0.984, none reach 0.90.** |

---

## Verification

```bash
python -m pytest tests
```

**36 tests.** Every one locks down a finding that cost real time to discover, so
re-checking it costs a second:

- the 15-minute grid holds; `(fips, ts)` unique across 249M rows; five-digit FIPS
- all twelve years load — including 2023's renamed column and 2024's extra one
- the Connecticut double-count window is **still present in the raw archive** and
  still excluded downstream (this test is designed to fail if ORNL ever fixes it)
- no county with a broken denominator reaches a model
- `fastcox` matches lifelines on tied stratified data, and sits nearer the
  likelihood maximum than lifelines does

The estimators were validated against a **planted** hazard ratio before being
allowed near real data: the stratified Cox recovers 0.85 to within 1%, and
dropping the strata returns **0.4672 — a 45% error with the smallest standard
error of any estimator.** The wrong model is the confident one.

---

## What has deliberately not been done

This is the part of the project that matters most, and it is a list of things
that are *absent on purpose*.

**Nothing was compared against income until the method was fixed.** The
estimators first saw only synthetic data with a planted effect; the model then
refused to run on an incomplete weather panel.

**The income-stratified control stayed locked until after M3.**
`analysis/export_negative_control.py` shipped every income cell `null` behind an
`--unlock` flag, used once, after the primary model had its answer.

**The decision rule's conditions are met.** The robustness clause was closed
by fitting the registered weighted model to all 33 variants (Amendments 8–11),
after finding the defect that had stopped every earlier attempt.

**Three pre-registered checks have not been run**, and are listed here rather
than left out:

- **Placebo window** — the same model on the 14 days *before* each storm.
- **Negative-control exposure** — county land area substituted for income.
- **Worst-case bounds** — whether the answer could flip if the unobserved
  counties were as unfavourable as possible.

They would strengthen the result; none is part of the section 6 decision rule
that produced the verdict.

**Power is computed before fitting, not after**, so a null cannot afterwards be
relabelled an underpowered shrug or the reverse.

**The scope is restricted and stated in the headline, not the appendix.** Any
eventual finding applies to **investor-owned utilities during geographically
widespread storms** — because those are the counties the archive can see, and
the storms that produce a within-episode contrast.

---

## Data

| Source | Shape | Role |
|---|---|---|
| [ORNL EAGLE-I](https://doi.org/10.6084/m9.figshare.24237376) 2014–2025 | 11.6 GB CSV, county × 15 min | The outage record |
| NOAA Storm Events | 771,302 events, 118,189 episodes | Exposure |
| EIA-861 | .xlsx in .zip, ~3,400 utilities | Ownership, service territory, self-reported SAIDI with *and without* major event days |
| Copernicus ERA5 | daily gust / temperature / precipitation | Objective severity |
| Census SAIPE / PEP | fixed-width + CSV | Income, poverty, population |
| USDA ERS RUCC | CSV | Rurality |

---

## Pipeline

```bash
python ingest/download.py                    # 11.6 GB, md5-verified against Figshare
python ingest/covariates.py                  # Census, USDA, EIA-861 -> county panel
python ingest/denominator.py                 # a customer count that can be divided by
python ingest/build_store.py                 # CSV -> DuckDB, presence tables, schema checks
python ingest/storms.py                      # NOAA Storm Events + NWS zone expansion
python ingest/fetch_era5_quarters.py --field gust    # then temp, then precip

python analysis/coverage.py                  # the M0 gate
python analysis/events.py                    # M1: construct events, sweep 27 parameter sets
python analysis/eligibility.py               # M1: apply the registered exclusions
python analysis/storm_join.py                # M2: match events to storm episodes
python analysis/attach_severity.py           # M2: severity, per Amendment 3
python analysis/run_model.py                 # M3 -- refuses to run on partial severity
python analysis/robustness.py --weighted     # Amendments 8-11: 33 variants, registered spec
python analysis/negative_control_model.py    # Amendment 7: the calm-day control
```

Every figure regenerates from these commands. `ingest/*_audit.json` and
`analysis/*_results.json` hold the machine output behind each claim.

The site is a static export:

```bash
cd web && npm run build
```

---

## Attribution and licences

Every input is public data, published for research use. None of it contains
personal information: the finest granularity anywhere in this project is a
county-level count or a utility's own federal filing.

- **EAGLE-I** — Brelsford, C. *et al.*, *A dataset of recorded electricity
  outages by United States county 2014–2022*, **Scientific Data** 11, 262
  (2024). Data: [10.6084/m9.figshare.24237376](https://doi.org/10.6084/m9.figshare.24237376),
  Oak Ridge National Laboratory. Redistributed here only as derived
  aggregates; `ingest/eaglei_manifest.json` records the exact file ids and
  md5s so the raw archive can be re-fetched from the publisher.
- **ERA5** — Generated using Copernicus Climate Change Service information,
  2026. Neither the European Commission nor ECMWF is responsible for any use
  of this data. Licence: CC-BY.
- **EIA-861**, **NOAA Storm Events**, **NWS zone–county correlation**,
  **Census SAIPE / PEP / cartographic boundaries**, **USDA ERS RUCC** — US
  federal government public data.

Raw archives are not committed to this repository. `data/` is git-ignored and
every source is re-fetchable from the scripts in `ingest/`, so the pipeline
reproduces without re-hosting anyone's files.

**If you run this yourself**, `ingest/era5.py` needs a free Copernicus CDS
account and the ERA5 licence accepted on the dataset page. The credential lives
in `~/.cdsapirc`, outside this repository. Do not commit it.
