# Blackstart — Findings

Running record of what the data turned out to be, as opposed to what it was
supposed to be. Each item is measured, reproducible from the scripts named
beside it, and several of them changed the design.

**Scope:** EAGLE-I 2014–2025, all twelve years, **249,316,543 observations**,
unless a section says otherwise. Sections marked *(2014–2017)* were measured on
the partial archive and are kept with their correction beside them, because the
correction is itself a finding. Storm Events figures are the full 2014–2025
panel except where 2015 is named. Event-segmentation figures are 2014–2017 and
will be restated when M1 opens.

---

## 1. The absence carries two meanings, and the file cannot tell them apart

`ingest/build_store.py`

EAGLE-I is sparse: one row per county per 15-minute tick, existing only while
someone was out. A county with no row either had nobody without power, or had
nobody watching. Every published analysis of this dataset reads the second as
the first.

The archive is assembled by scraping utilities' public outage maps, so the
distinction is not academic — it is the whole design.

**Confirmed about the grid itself:** the 15-minute interval is real (39,932 of
40,211 stamp transitions in 2014–2015 are exactly 15 minutes), `(fips, ts)` is
unique across 43 million rows, every FIPS code is 5 digits, and no FIPS changes
county name within the loaded years. The series is well-formed. It is only its
silence that is ambiguous.

---

## 2. The naive equity story is false, and it was checked before it was pitched

`analysis/coverage.py` · full-archive numbers in
[`Blackstart_M0_Summary.md`](Blackstart_M0_Summary.md)

The intended headline was *"the poorest counties are invisible in the outage
data."* The conclusion survived full re-measurement. The magnitudes did not.

On all twelve years, coverage is graded by ownership and flat in income: the
never-observed and under-25%-covered bands both have a **median non-IOU utility
share of 1.00**, while median income across every coverage band sits between
$60,324 and $62,950. **465 counties, 20.1 million people, appear in under 75%
of the 134-month panel.** The 2014–2017 figures below overstated the missing
population by a factor of 24, because EAGLE-I's collection grew from 2,152
counties in 2014 to 3,076 in 2025.

*(2014–2017, retained for the record:)*

| Characteristic | Observed (median) | Never observed (median) | p |
|---|---|---|---|
| Median household income | $60,807 | $61,013 | **0.48** |
| Poverty rate | 13.7% | 12.8% | 0.032 |
| Rural-urban continuum code | 6 | 9 | 1.7e-41 |
| Population | 28,356 | 7,254 | 2.7e-43 |
| Non-IOU share of utilities | 0.70 | **1.00** | 1.1e-61 |

Never-observed counties are **not poorer**. They are smaller, more rural, and
served entirely by cooperatives and municipal utilities — the typical one has a
non-IOU utility share of exactly 1.00.

Logistic regression of *does this county ever appear*, n = 3,121,
pseudo-R² = 0.289: non-IOU share of utilities **OR 0.003, 95% CI
[0.001, 0.007], p = 2.5e-35**. Conditional on size, rurality and ownership,
richer counties are very slightly *less* likely to be observed
(OR 0.978 per $1,000, p = 1.4e-04).

**Design consequence.** Income is close to orthogonal to being observed, so an
income effect measured inside the observed sample is not manufactured by the
sampling. But the observed sample is the investor-owned, more urban half of the
country. That restriction belongs in the headline, not the appendix.

---

## 3. The mechanism reproduces a number it was never fitted to

`analysis/coverage.py`

Ownership is built from EIA-861 — different agency, mandatory annual filing,
not a scrape. Against ORNL's own published state coverage for 2022:

| | n | Pearson r | Spearman ρ | p |
|---|---|---|---|---|
| Published coverage vs non-IOU share | 50 states | −0.685 | **−0.785** | 1.5e-11 |
| Published coverage vs cooperative share | 50 states | −0.356 | −0.514 | 1.3e-04 |

Nebraska, the only entirely publicly-owned power state in the country, sits at
**48.0% coverage** — and its covered-customer count does not move by a single
meter across 2022 (min 496,518, max 496,518, of 1,034,499). That is not a
scraper flickering. That is a fixed set of utilities that never report.

---

## 4. The customer denominator is wrong for 66 counties covering 6.9 million people

`analysis/events.py`

The archive ships `MCC.csv`, a modelled electricity customer count per county.
It is the obvious denominator for normalising an outage into a percentage, and
it is what any analyst would reach for.

Across counties it behaves sensibly — the median county has **0.51 customers
per resident** (p25 0.42, p75 0.61), which is what households-plus-businesses
should look like.

Then:

| County | Population | MCC customers | Ratio |
|---|---|---|---|
| Buena Vista city, VA | 6,566 | **1** | 0.0002 |
| Wahkiakum County, WA | 4,765 | **1** | 0.0002 |
| Henderson County, NC | 119,230 | **24** | 0.0002 |
| Waynesboro city, VA | 23,182 | **6** | 0.0003 |
| New Hanover County, NC | 238,852 | 2,544 | 0.011 |
| Durham County, NC | 336,892 | 6,008 | 0.018 |

**66 counties, home to 6,890,986 people, report fewer than 0.15 customers per
resident.** In 235 counties, EAGLE-I records more customers out at some moment
than MCC says the county has customers at all — Buena Vista peaks at 1,420
customers out against a modelled count of 1, a ratio of 1,420×.

This fails silently. Divide by it and you get a plausible-looking percentage
that is wrong by two orders of magnitude, in counties large enough to matter.
North Carolina appears repeatedly, suggesting a state-level allocation failure
rather than scattered noise.

A first guess that the problem was Virginia's independent cities was **wrong**:
as a class they are fine (0.462 customers per person, versus 0.449 for Virginia
counties).

Counting both tails of the plausible band (0.15–1.20 customers per resident),
**83 counties covering 7,957,678 people** have a denominator that cannot be
divided by.

### The repair, and its limits

`ingest/denominator.py`

EIA-861 knows how many customers each utility has but not where they live.
The service territory file knows which counties each utility serves but not how
many customers are in each. Neither answers the question alone. Allocating each
utility's customers across its counties in proportion to population, then
summing per county, matches **11,393 of 11,740 (97.0%)** territory rows and
yields 139,997,475 allocated customers.

Checked rather than asserted, against MCC on the 3,024 counties where MCC is
credible:

| | |
|---|---|
| Median customers per resident, allocated | 0.482 (MCC: 0.508) |
| Spearman ρ | **0.921** |
| Pearson r on log₁₀ | 0.927 |
| Median ratio allocated ÷ MCC | 0.956 |
| **Agreement within ±25%** | **43.8%** (p10 0.45, p90 1.70) |

So the allocation is right on average and right in rank, and **individually
noisy** — a single county's allocated count can be half or 1.7× the shipped
one. That is exactly why it is used as a repair and not as a replacement:
MCC where MCC is credible (3,037 counties), allocation where it is not (92),
population scaled at the 0.510 anchor as a last resort (15). The rule that
produced each county's denominator is recorded alongside it, so any result can
be traced back to it.

**Design consequence.** Any relative threshold or per-capita normalisation uses
this repaired denominator, never MCC as shipped.

---

## 5. Storm Events splits along exactly the fault line that matters

`ingest/storms.py`

NOAA files each event against either a county (`CZ_TYPE` 'C') or an NWS
forecast zone ('Z'). Zones are not counties. In 2015, the split is perfect:

| Filed by **zone** — unplaceable on a county | Filed by **county** |
|---|---|
| Winter Weather, Winter Storm, Heavy Snow, Blizzard | Thunderstorm Wind |
| High Wind, Strong Wind | Hail |
| Cold/Wind Chill, Extreme Cold/Wind Chill | Flash Flood, Flood |
| Drought, Dense Fog, High Surf | Tornado, Lightning, Heavy Rain |
| **100% zone-filed** | **0% zone-filed** |

Ice and wind take days to restore. Thunderstorms take hours. **Taking only
county-filed events would have meant studying restoration times for exactly the
storms that restore fastest** — a bias that would have looked like a clean
dataset.

Adding the NWS zone–county correlation file lifts placement from **60.6% to
92.2%** of all 2015 events. Of the 4,505 still unplaceable, 2,513 (55.8%) are
marine or coastal events with no land customers; the non-marine residual is
1,992 events, 3.4% of the year, from zones redrawn since the 2024 snapshot.
Counted, not dropped.

Also measured for 2015: coordinates present on only **64.4%** of events,
`MAGNITUDE` populated on **49.5%**, and 0 rows ending before they begin.

---

## 6. Two clocks, and one of them is ambiguous by an hour

`ingest/storms.py`

EAGLE-I timestamps are **UTC** — stated by the publisher, and confirmed
independently here: the national customers-out profile peaks at 22Z and troughs
at 09Z (US evening and pre-dawn), and there is no DST discontinuity at either
2016 transition.

Storm Events files **local** time with a standard-time offset in `CZ_TIMEZONE`
("EST-5", "CST-6"). NOAA is not consistent about whether summer events are
filed in local standard or local daylight time. That is a one-hour ambiguity
affecting **36,763 of 57,907 rows (63.5%)** in 2015.

Both readings are carried as separate columns rather than one being chosen
silently, so M2 can test whether any result depends on the choice.

---

## 7. The county universe is not stable across a twelve-year panel

`ingest/covariates.py`

- **Connecticut abolished its counties.** Census PEP 2023 uses nine planning
  regions (09110–09190); EIA-861 2023 still files under the old county *names*;
  SAIPE switches vintage between 2019 and 2022. A naive FIPS join drops 3.6
  million people without raising an error.
- **Alaska keeps re-cutting its census areas.** EIA-861 2023 still reports
  service territory for `Valdez Cordova`, `Wrangell Petersburg`,
  `Prince of Wales Ketchikan` and `Skagway Hoonah Angoon`. One row names the
  county `Not Applicable`. EAGLE-I reports `02261 Valdez-Cordova` through 2020
  and `02063 Chugach` by 2025 — the split took effect in 2019 and the archive
  followed it years later.

### EAGLE-I changes Connecticut's geography in the middle of 2025, and overlaps

Scanned directly from the raw files. EAGLE-I uses the eight old Connecticut
counties from 2014 through **2025-06-02**, and the nine planning regions from
**2025-05-29** onward. Those dates overlap.

| Date | Old-county rows | New-region rows | Old customer-ticks | New customer-ticks |
|---|---:|---:|---:|---:|
| 2025-05-28 | 326 | 0 | 6,951 | 0 |
| **2025-05-29** | **313** | **166** | **23,230** | **25,095** |
| 2025-05-30 | 0 | 467 | 0 | 26,192 |
| 2025-05-31 | 30 | 663 | 1,165 | 52,358 |
| 2025-06-02 | 5 | 395 | 5 | 6,747 |

On **2025-05-29 both geographies are fully live at once**, so summing
Connecticut that day counts most of its outages twice, with a small tail of
stragglers through 2 June. Nationally the distortion is minor; for anything
about Connecticut it is not.

The operational consequence is larger than the double count: the crosswalk
cannot be applied per *year*, because a single archive year contains two
incompatible geographies. It has to be applied per *timestamp*.

EIA county-name resolution currently stands at **11,746 of 11,782 rows
(99.69%)**. All 36 failures are one of those two classes. They are being
handled with an explicit sourced crosswalk, not fuzzy matching: fuzzy-matching
a geography change produces a number, and the number is wrong.

---

## 8. EIA's ownership file covers only half the utilities that matter

`ingest/covariates.py`

`Sales_Ult_Cust` — the obvious source for utility ownership — covers **1,533 of
the 2,912 utilities** in the service territory file. The 1,680 missing are
short-form filers: overwhelmingly small cooperatives and municipals, which is
precisely the population whose absence from the outage record is under test.

Using it alone would have biased the mechanism variable toward zero. Ownership
is now taken from `Utility_Data` + `Short_Form` + `Frame`, giving 3,419
classified utilities (1,827 Municipal, 861 Cooperative, 177 Investor Owned) and
**100%** coverage of territory-county rows.

---

## 9. The collector itself goes dark, and that is a different failure

`analysis/coverage.py`

**1,947 of 391,568 fifteen-minute stamps (0.497%) have no observation from any
county in America**, across 494 separate gaps. The longest single national blind
spot runs **24.5 hours**, from 2015-01-06 22:45 to 2015-01-07 23:15.

### About 39% of those blind spots are the same missing holiday

The next-longest gaps are not storms or server failures. They are file
boundaries:

| Years | Last timestamp in the annual file |
|---|---|
| **2014–2021** | `12-31 00:00:00` |
| 2022–2025 | `12-31 23:45:00` |

For eight consecutive years the archive stops at midnight on 31 December and
resumes at midnight on 1 January. **The whole of New Year's Eve is absent from
2014 through 2021** — roughly 760 of the 1,947 unobserved stamps.

Anyone computing an annual outage total from these files is missing one day per
year for eight years, and the missing day is a public holiday with heavy
residential load.

A county absent from a tick may have had power. A tick absent from the archive
means nobody was recording, and every outage running through it is invisible
nationwide. The publisher's coverage figures are expressed as a customer
fraction and do not account for this at all.

---

## 10. The unit of analysis does not exist and had to be built

`analysis/events.py`

There are no outages in this data, only a counter. Events are constructed by
cutting each county's series into runs, with three choices that matter:

- Runs are measured in **live ticks** from the national tick calendar, not
  wall-clock time, so a collector gap does not manufacture two short outages
  out of one long one — a failure that would bite hardest during large events,
  which is when the collector is most likely to fall over.
- An event touching a collection gap has an **unknown end**. It is flagged as
  censored rather than being averaged in at a duration nobody observed.
- The grid is 15 minutes, so every duration is **interval-censored** by
  construction.

At the current default parameters, 2014–2017: **247,728 events across 2,685
counties**, median span 1.75 h, p90 6.5 h, p99 31.0 h, and **1.74% censored by
a collection gap**.

Sanity check on the tail: the longest genuine events include Roane and Clay
counties, West Virginia, beginning 2016-06-23 09:30 with 74% and (per the
broken MCC denominator) over 100% of customers out for roughly 340 hours — the
June 2016 West Virginia floods, one of the deadliest US flood events of the
decade. The segmentation finds real catastrophes.

It also finds artifacts: LaSalle Parish, Louisiana shows a 1,046-hour "event"
peaking at 261 customers — a small persistent count that never clears the
floor. Distinguishing the two is what the parameter sweep is for, and the sweep
is a deliverable rather than an appendix.

### The sweep says which conclusions are safe and which are not

27 parameter sets, crossing gap tolerance (1, 2, 4 ticks) × absolute floor
(10, 25, 100 customers) × relative floor (0%, 0.5%, 2% of customers):

| | Min | Max | Ratio |
|---|---|---|---|
| **Events counted** | 91,603 | 1,155,268 | **12.6×** |
| **Median duration (h)** | 1.75 | 2.00 | **1.14×** |

**How many outages there are is almost entirely an artifact of the analyst's
threshold. How long the typical one lasts is not.** A twelve-fold swing in
count produces a fourteen-percent swing in median duration.

This is the single most useful thing M1 has produced, because Blackstart's
outcome is a duration. Any claim of the form "county X has more outages" would
be unsupportable on this data; a claim of the form "restoration takes longer in
county X" survives the choices. The pre-registration fixes one parameter set as
primary and requires the headline to hold across all 27.

---

## 11. The reliability metric excludes the days the harm happens

`analysis/med_exclusion.py`

Utilities report reliability to EIA under IEEE Standard 1366, which permits
excluding "major event days". Form 861 asks for SAIDI **both ways, in adjacent
columns**, and utilities fill both in — so this needs no modelling and no
EAGLE-I at all. It is arithmetic on 8,922 utility-year filings from 1,069
utilities, 2014–2023, covering 129–151 million customers.

SAIDI is minutes of interruption per customer per year.

| Year | With major event days | Without | Hidden | Share hidden |
|---:|---:|---:|---:|---:|
| 2014 | 222.2 | 108.5 | 113.7 | 51.2% |
| 2015 | 206.7 | 113.2 | 93.5 | 45.2% |
| 2016 | 253.1 | 117.0 | 136.1 | 53.8% |
| 2017 | 480.3 | 114.5 | 365.8 | **76.2%** |
| 2018 | 350.1 | 117.5 | 232.6 | 66.5% |
| 2019 | 287.3 | 119.0 | 168.3 | 58.6% |
| 2020 | 498.3 | 119.2 | 379.1 | **76.1%** |
| 2021 | 443.4 | 121.5 | 322.0 | 72.6% |
| 2022 | 338.7 | 125.7 | 213.0 | 62.9% |
| 2023 | 343.5 | 118.4 | 225.1 | 65.5% |

**The exclusion removes between 45% and 76% of all recorded outage time, every
year, for a decade.**

Look down the "Without" column: 108, 113, 117, 114, 117, 119, 119, 121, 125,
118. It barely moves. Now the "With" column: 222, 207, 253, 480, 350, 287, 498,
443, 339, 343 — it more than doubles and halves again.

**Every scrap of year-to-year variation in American electricity reliability
lives inside the excluded days.** The published metric is not merely
incomplete; it is stable *because* the variation has been removed from it, and
the variation is the part that hurts people.

Across individual filings the median utility-year hides 38.3 minutes and 30.2%
of its outage time, but **32.4% of utility-years hide more than half**, and the
tail is severe:

| Year | Utility | Customers | With MED | Without | Hidden |
|---|---|---:|---:|---:|---:|
| 2021 | Navasota Valley Electric Coop (TX) | 20,524 | 31,626 | 471.8 | **21.6 days** |
| 2021 | South Louisiana Electric Coop (LA) | 21,138 | 21,926 | 145.6 | 15.1 days |
| 2018 | Three Notch Electric Membership (GA) | 15,297 | 20,818 | 553.9 | 14.1 days |
| 2022 | Lee County Electric Coop (FL) | 237,333 | 13,290 | 71.4 | 9.2 days |

Customer-weighted and pooled across the decade, cooperatives hide the most in
absolute terms (286.9 min/customer/year) and public power the least (123.6),
with investor-owned in between (232.6) — but the *share* hidden is remarkably
constant across ownership at 62–66%.

One filing in 8,923 was dropped as incoherent (outage time went *up* when major
event days were removed).

---

## 12. One archive, three schemas

`ingest/build_store.py`

The twelve annual CSVs do not share a header.

| Years | Columns |
|---|---|
| 2014–2022, 2025 | `fips_code, county, state, customers_out, run_start_time` |
| **2023** | `fips_code, county, state, `**`sum`**`, run_start_time` |
| **2024** | `... customers_out, run_start_time, `**`total_customers`** |

2023 renames the outage column to `sum`. 2024 adds a per-county customer total
that no other year carries.

This was found the way it should be found — the typed reader **crashed** on
2023 rather than continuing. A more forgiving reader (`pd.read_csv` followed by
column selection) would have produced a year of nulls and carried on, and an
entire year of the panel would have quietly gone missing. The loader now reads
each file's header and adapts.

The 2024 `total_customers` column is a second opinion on the denominator that
MCC.csv gets wrong for 83 counties (§4), from the publisher, at row level and
contemporaneous rather than a 2022 snapshot. It is worth checking MCC against.

---

## 13. ERA5 knows a storm happened; it does not know how bad it was

`analysis/severity_validation.py`

The pre-registration takes severity from reanalysis rather than from Storm
Events' self-reported `MAGNITUDE`. A probe over Iowa on 2020-08-10 — the
Midwest derecho — returned an ERA5 daily maximum gust of **53 km/h** against
measured gusts above 200. That prompted a proper check before anything was
fitted on it.

**Measured and estimated reports are never pooled.** Storm Events records
`MAGNITUDE_TYPE`: `MG` is an anemometer reading, `EG` is somebody's estimate.
176,658 land wind reports are estimates and only about 69,000 are measurements.
Validating a physical model against an eyeball is a test of the eyeball.

### It cannot rank intensity — and the failure is inverted

Against measured gusts, January/February/June 2020, n = 2,561: Pearson
**r = −0.054**, Spearman **ρ = −0.050**.

| Reported | n | ERA5 mean | Ratio |
|---|---:|---:|---:|
| <40 kt | 130 | 20.0 m/s | 1.03 |
| 40–50 kt | 346 | 18.6 | 0.76 |
| 50–60 kt | 1,467 | 18.2 | 0.65 |
| 60–70 kt | 443 | 18.5 | 0.55 |
| **70 kt+** | 175 | **17.5** | **0.41** |

Reported intensity rises **122%** across those bands. ERA5 **falls 13%**.

Two things were ruled out before blaming ERA5. Switching from an area-weighted
county mean to the county's maximum grid cell — a fairer comparison to a point
report — moved r from −0.054 to +0.035. Not the aggregation. And the prior
hypothesis, that ERA5 would handle synoptic High Wind well and convective
Thunderstorm Wind badly, was **wrong**: High Wind is the worse of the two
(r = −0.151 against +0.157).

The physical reading is that a reported magnitude is a *point* extreme, and the
more extreme it is the smaller the structure producing it — so a 28 km cell
averages away most of exactly the events that report highest.

### But it detects storm days, and best where it matters most

The pre-registration does not ask severity to rank storms. It asks it to
*control* for whether the weather was bad. Measured against every county-day,
storm and calm alike:

| Period | County-days | Storm mean | Calm mean | AUC | Cohen's d |
|---|---:|---:|---:|---:|---:|
| January 2020 | 96,627 | 21.25 m/s | 10.97 | **0.949** | **2.43** |
| February 2020 | 90,393 | 20.29 | 11.36 | **0.926** | 2.14 |
| June 2020 | 93,510 | 14.22 | 10.86 | 0.686 | 0.74 |
| All three | 280,530 | 17.09 | 11.06 | 0.788 | 1.21 |

A 28 km cell resolves a 500 km winter system and cannot resolve a 5 km
thunderstorm outflow, and the numbers say precisely that. **The seasons where
ERA5 is strongest are the ice and wind events that cause multi-day
restorations** — which is the population this project exists to study.

Ranking each county-day within its own county's distribution keeps almost all
of that discrimination (AUC 0.778 vs 0.788) while removing the problem that
15 m/s is routine in Wyoming and remarkable in Alabama.

**Consequence:** [Amendment 3](PREREGISTRATION.md). Severity enters as an
ordinal county-relative percentile interacted with storm class, measured `MG`
magnitude is added as a complementary control, and no claim is made that
convective severity is fully controlled.

### A note on what this cost

Testing this required three months of ERA5, not the full panel. Had the
validation run after the full fetch, it would have consumed roughly nineteen
hours of queue time to reach the same conclusion.

Also measured, and contrary to expectation: **per-year CDS requests are slower
than per-month ones**, because the daily-statistics product is derived on
demand from the underlying hourly fields, so server cost scales with the period
requested and queue position is not the binding constraint. One month, one
variable, CONUS: **8m 24s**. One year, same variable: **still queued after 25
minutes**. The fetcher was reverted to monthly.

---

## 14. The identifying sample is 76% of the headline, and it is not concentrated

`analysis/effective_sample.py`

263,118 matched events is a headline, not an identifying sample. The registered
design compares counties hit by the **same** storm episode with episode fixed
effects, and under that design two large groups contribute nothing at all: an
episode containing one county has no contrast, and an episode whose counties
all sit in one income quartile is absorbed entirely by its own fixed effect.

The dangerous version of this failure is not that the sample shrinks. It is
that a handful of unusually widespread episodes ends up carrying the whole
estimate while the aggregate still *looks* like a quarter of a million
observations — producing a confident coefficient with a tight interval resting
on almost nothing. So it was measured before any model was fitted.

Of 260,268 matched events with county income across 50,910 episodes:

| Counties per episode | Episodes | Events | % of events |
|---|---:|---:|---:|
| 1 county | 23,485 | 31,745 | 12.20 |
| 2–4 | 18,261 | 72,107 | 27.70 |
| 5–9 | 6,353 | 69,250 | 26.61 |
| 10–24 | 2,584 | 70,365 | 27.04 |
| 25–99 | 227 | 16,801 | 6.46 |

| Multi-county episodes, income spread | Episodes | Events | % of events |
|---|---:|---:|---:|
| All counties in one quartile | 7,255 | 31,607 | 12.14 |
| Spans 2 quartiles | 12,029 | 66,827 | 25.68 |
| Spans 3 | 5,923 | 73,303 | 28.16 |
| Spans all 4 | 2,218 | 56,786 | 21.82 |

**Identifying set: 196,916 events across 20,170 episodes — 75.66% of the
headline.** Episodes spanning Q1 and Q4, the contrast the estimand is stated
in, carry 76,717 events across 4,261 episodes (29.5%).

The 24.34% that drops out does so for a structural reason, not at random:
12.2% are single-county episodes and 12.1% are multi-county episodes with no
income variation. Both are, on average, smaller and more local storms.

### It is not concentrated, which is the part that mattered

| | |
|---|---|
| Largest single episode | **0.24%** of identifying events |
| Top 10 episodes | 1.43% |
| Top 100 | 7.26% |
| Top 1,000 | 28.35% |
| **Episodes needed to reach 50%** | **3,050** |
| Episodes needed to reach 90% | 13,127 |
| Gini of episode sizes | 0.511 |

No small group of storms carries the estimate. It would rest on thousands of
episodes.

### And the fixed effects leave enough income variation to work with

| | |
|---|---|
| Income SD across all matched counties | $17,248 |
| Income SD **within** episode | **$10,809** |
| **Share of income variance surviving the fixed effects** | **39.3%** |
| Median within-episode income range (identifying set) | $19,533 |
| p90 within-episode income range | $45,959 |
| Median counties per identifying episode | 4 |

Episode fixed effects absorb 61% of the income variance, which is what they are
for. The 39% left is the variation the estimand is measured on, and a median
within-episode income range of $19,533 spans roughly a full national quartile
(cuts at $52,476 / $60,833 / $70,598).

**Design consequence.** The estimand is identified, and the eventual result
generalises to **geographically widespread storms**. Isolated single-county
events cannot enter a within-storm comparison and are not represented. That
restriction joins the investor-owned restriction from §2 in the headline rather
than the appendix.

---

## 15. The storm panel

`ingest/storms.py`

2014–2025: **771,302 events in 118,189 episodes**, across 3,311 counties.
County placement rises from **57.1% to 93.3%** with the zone expansion; 52,061
events remain unplaceable. The daylight-saving ambiguity described in §6
affects **506,008 events (65.6%)** of the panel.
