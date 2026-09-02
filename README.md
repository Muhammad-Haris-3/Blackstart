# Blackstart

**The counties missing from America's outage data are not the poor ones. They
are the ones served by cooperatives — and nobody has ever counted them.**

Blackstart reconstructs power-restoration times for every US county from
11.6 GB of 15-minute outage observations, and asks whether people hit by the
*same storm* wait longer for their lights depending on where they live.

Before it asks that, it establishes whether the question can honestly be
answered at all.

> **Status: M0 complete.** No restoration time has been computed and no county
> has been described as under-served. The [M0 summary](Blackstart_M0_Summary.md)
> re-measures the [blueprint](Blackstart_Blueprint.md) on all twelve years and
> corrects it; the pre-registration fixing the decision thresholds is committed
> before any restoration time exists.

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

Measured on **249,316,543 observations**, 2014–2025, all twelve years. Full
record in [`Blackstart_M0_Summary.md`](Blackstart_M0_Summary.md).

Counties grouped by how much of the 134-month panel they appear in:

| Band | Counties | Population | Median income | Non-IOU share |
|---|---:|---:|---:|---:|
| Never | 44 | 330,783 | $62,950 | **1.00** |
| Under 25% of panel | 51 | 596,047 | $60,328 | **1.00** |
| 25–75% | 370 | 19,194,750 | $60,858 | 0.80 |
| 75–99% | 1,212 | 97,481,067 | $61,275 | 0.67 |
| 99–100% | 1,444 | 212,464,110 | $60,324 | 0.67 |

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

### The second thing it did was correct its own first answer

The blueprint measured coverage on 2014–2017 and found 264 counties and 8.3
million people never observed. On the full archive it is **50 counties and
348,001 people** — the partial sample overstated the missing population **by a
factor of 24**, because EAGLE-I's collection expanded from 2,152 counties in
2014 to 3,076 in 2025 and the early years measure the programme's infancy.

### And it found the archive is missing New Year's Eve, eight years running

The annual files for **2014–2021 all stop at `12-31 00:00:00`**; 2022 onward run
to `23:45`. The whole of 31 December is absent for eight consecutive years,
accounting for about **39% of every national blind spot in the archive**.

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
