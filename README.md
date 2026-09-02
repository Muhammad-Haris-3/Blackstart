# Blackstart

**The counties missing from America's outage data are not the poor ones. They
are the ones served by cooperatives — and nobody has ever counted them.**

Blackstart reconstructs power-restoration times for every US county from
11.6 GB of 15-minute outage observations, and asks whether people hit by the
*same storm* wait longer for their lights depending on where they live.

Before it asks that, it establishes whether the question can honestly be
answered at all.

> **Status: M0 in progress.** No restoration time has been computed and no
> county has been described as under-served. The
> [blueprint](Blackstart_Blueprint.md) fixes what was measured before the
> project started; the pre-registration fixing the decision thresholds is
> committed before any restoration time exists.

---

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

## What M0 established

Measured on 43,013,005 observations, 2014–2017 — four of the twelve years.
Full record in [`Blackstart_Blueprint.md`](Blackstart_Blueprint.md).

- **264 of 3,144 counties never appear in the outage record at all**, home to
  **8.3 million people**.
- **1.15% of the timeline has no observation from any county in America.** The
  longest single national blind spot runs **24.5 hours**.
- A county served entirely by cooperatives and municipal utilities has
  **0.3% the odds** of appearing in the record as an otherwise identical county
  served by investor-owned utilities (OR 0.003, 95% CI [0.001, 0.007]).
- The publisher's own figures put **12.3 to 17.4 million US electricity
  customers** outside the record in 2022. Nebraska — the only entirely
  publicly-owned power state in the country — sits at **48% coverage**, flat,
  all year.

### The first thing this did was break its own pitch

The intended headline was *"the poorest counties are invisible."* It is false.

Never-observed counties are **not poorer** (median income $61,013 vs $60,807,
p = 0.48). They are **smaller, more rural, and co-op served**. Conditional on
those, richer counties are if anything very slightly *less* likely to be seen.

That changes the project rather than ending it: income is close to orthogonal
to being observed, so an income effect measured inside the observed sample is
not manufactured by the sampling — but the observed sample is the
investor-owned, more urban half of the country, and that restriction belongs in
the headline rather than the appendix.

### The mechanism reproduces a number it was never fitted to

The ownership variable is built from EIA-861, a mandatory annual filing to a
different agency. Against ORNL's own published state coverage for 2022:
**Spearman ρ = −0.785, p = 1.5e-11, n = 50 states.**

## What the publisher already publishes

Checked before claiming novelty. ORNL publishes customer-weighted coverage by
**state and year for 2018–2022**, and a data-quality index by FEMA region. Both
are used here as validation targets. What does not exist anywhere: any
**county-level** coverage figure, any coverage figure for **seven of the twelve
archive years** (2014–2017, 2023–2025), and any accounting of the **time** the
collector was dark.

## Data

| Source | Shape | Role |
|---|---|---|
| [ORNL EAGLE-I](https://doi.org/10.6084/m9.figshare.24237376) 2014–2025 | 11.6 GB CSV, county × 15 min | The outage record |
| EIA-861 | .xlsx in .zip, ~3,400 utilities | Ownership, service territory, self-reported SAIDI with *and without* major event days |
| Census SAIPE / PEP | fixed-width + CSV | Income, poverty, population |
| USDA ERS RUCC | CSV | Rurality |
| NOAA Storm Events | free text + points | Exposure (M2) |

## Pipeline

```bash
python ingest/download.py          # 11.6 GB, md5-verified against Figshare
python ingest/covariates.py        # Census, USDA, EIA-861 -> county panel
python ingest/build_store.py       # CSV -> DuckDB, presence tables, schema checks
python analysis/coverage.py        # the M0 gate
```

Every figure in the blueprint regenerates from these four commands.
`ingest/*_audit.json` and `analysis/coverage_results.json` hold the machine
output behind each claim.
