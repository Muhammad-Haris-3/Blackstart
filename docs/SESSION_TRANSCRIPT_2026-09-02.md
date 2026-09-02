# Blackstart — session transcript, 2026-09-02 → 03

My responses from this session, as written. Turn markers added for navigation
only; the response text is unchanged.

---

## Turn 1 — Pitch two centerpiece projects

I read through the four repos before answering — here's what I'm working from.

### What your portfolio actually is

Stripped of subject matter, every one of your projects makes the same move: **the data is lying in a specific, structural way, and the project's deliverable is the proof of the lie plus an honest measurement of what's left.**

- **Downfall** — the absence isn't recorded (censoring), and the measurement causes the outcome it describes.
- **Sawtooth** — the summary hides the shape... except it doesn't, and you published that.
- **GridCast** — everyone forecasts, nobody keeps score, so scoring *is* the product.
- **Bellwether** — the model decays and nobody measures it; the guarantee is enforced by DB grant, not by good intentions.

The recurring signature: pre-registration before the model exists, a validation set where the truth is already known, a threshold you can fail, and a `FINDINGS.md` that documents you weakening your own story first. That's the asset. Whatever comes next has to inherit it.

**What the portfolio is missing** (and what the next one must add): large-scale record linkage / entity resolution, survival analysis, and an explicit causal identification strategy. Sawtooth was predictive-with-a-null. Nothing yet says "I can defend a causal claim."

Both pitches below are built on that gap.

---

# Pitch 1 — **Blackstart**
### *"The counties that vanish from the outage data are the counties that stay dark longest."*

**The problem.** After a storm, the harm isn't the outage — it's the *duration*. Three hours is an inconvenience; three days kills people on oxygen concentrators and empties refrigerators of insulin. Utilities self-report reliability (SAIDI/SAIFI) to EIA, and the standard they report under permits them to **exclude "major event days"** — i.e. exactly the days the harm happens. There is no public, independent, national measurement of how long restoration actually takes, or for whom.

**The measurement trap — this is the Downfall move, and it's your entry point.** EAGLE-I is *scraped from utility outage maps*. A utility without a public outage map produces zero recorded outages. Map sophistication correlates with utility size, revenue, and urbanity — so the systems most likely to restore slowly are the ones most likely to be **missing entirely**. Any naive "poor counties wait longer" finding is contaminated by precisely the bias it's trying to measure. **So the first deliverable is the coverage model, not the equity finding.**

**The datasets (all public, all genuinely nasty):**

| Source | Size / shape | Why it hurts |
|---|---|---|
| **EAGLE-I** (ORNL) 2014–2022 + annual 2023/24/25 releases | ~0.7–1.2 GB CSV *per year*, ~8–10 GB total, county × 15-min | Hundreds of millions of rows; DuckDB/Postgres territory, not pandas-in-memory |
| **NOAA Storm Events** | 1950–present, episodes/events/narratives | Free-text narratives, missing/point-only lat-lons, inconsistent severity coding |
| **ASOS/ISD or ERA5** | reanalysis/station weather | Objective gust/ice/temp, because Storm Events severity is self-reported |
| **DOE OE-417** disturbance reports | ~2002–present, free text | Independent partial ground truth — no join key to anything |
| **HIFLD service territories + EIA-861** | polygons + utility panel | Ownership type (IOU/co-op/muni), customer counts, and the **self-reported SAIDI you get to check** |
| **ACS / FEMA NRI / CDC SVI** | tract & county | The exposure covariates |

**Joins with no primary keys — four of them, stacked:**
1. Outages are *county × time*; service territories are *polygons that cross counties* → population-weighted areal interpolation to attribute an outage to a utility.
2. Storms are *points and paths*; outages are *county-hours* → fuzzy spatiotemporal join, where the tolerance window is a researcher degree of freedom you must pre-register and then sensitivity-test.
3. OE-417 ↔ EAGLE-I has **no key at all** → probabilistic record linkage on free-text utility name + state + date + magnitude.
4. Utility names are inconsistent across HIFLD, EIA-861 and OE-417 → entity resolution before anything else works.

**And the unit of analysis doesn't exist in the data.** There is no "outage event" — only a counter. You have to *construct* events from the 15-min series (baseline estimation, threshold + persistence rules, change-point detection), define restoration as time-to-X%-recovery, and then show every headline result survives your segmentation choices.

**The techniques:**
- **Survival analysis, done properly:** Cox PH and AFT on time-to-restoration with **shared frailty by utility**; competing risks (recovered vs. rolled into a second storm) via Fine–Gray; **interval censoring** because you only observe a 15-minute grid; left truncation for events in progress at a file boundary; Schoenfeld residuals to test PH rather than assume it.
- **Hierarchical modelling:** county nested in utility nested in state (statsmodels MixedLM, or PyMC if you want the Bayesian version) — ignoring that clustering is the standard error in this literature.
- **Causal identification:** matched within-storm design — pairs of counties hit by the *same* storm episode, same wind-severity band, same utility ownership type, differing in median income, with **storm-episode fixed effects**. Plus placebo windows (pre-storm), negative-control outcomes (blue-sky outages), and Rosenbaum bounds / E-values for unobserved confounding.
- **Systemic missingness:** model P(county appears in EAGLE-I) from utility type and size; IPW-correct; and report **Manski-style worst-case bounds** so the headline arrives with a floor and a ceiling instead of a fake point estimate.
- **ML:** gradient-boosted survival (scikit-survival RSF / XGBoost AFT) predicting restoration time from hour 1 of an event, validated on *held-out storm seasons*, scored with Harrell's C, time-dependent AUC and Brier — SHAP used descriptively, with the causal claim reserved for the matched design.

**The Wow Factor — three, in order of impact:**
1. **"Same storm. Same measured wind. Same utility. The poorest quartile of counties waits X% longer to get power back."** The within-storm comparison pre-kills the only objection a stakeholder will raise ("they just get worse weather").
2. **"Utilities' own reliability numbers exclude the days that matter."** Reconstruct SAIDI from raw data, compare to EIA-861 self-reported, and quantify how many customer-hours the major-event-day exclusion makes disappear. That's a standalone headline and it's fully checkable.
3. **You publish the correction of your own first answer.** Naive estimate → coverage-bias-corrected estimate → the naive one was wrong by this much. That's the Sawtooth credential, applied to a positive result instead of a null.

**The visual:** an animated national restoration map for Uri or Beryl where counties with no coverage are drawn as **holes** — the absence made literally visible. That single image is your portfolio thumbnail.

**Built-in kill criterion:** if the coverage model shows missingness is non-ignorable and the bounds are too wide to separate income quartiles, the answer is *"this question cannot be answered with public data, and here is the proof."* Publishable either way.

---

# Pitch 2 — **Chokepoint**
### *"Six suppliers, one factory. Nobody can tell, because no public dataset connects a plant to a pill."*

**The problem.** Roughly 300 drugs sit in active shortage at any time — sterile injectables, chemotherapy agents, ADHD medication. Hospitals ration. The FDA publishes a shortage list, but it's **self-reported by manufacturers**, with reasons given as vague strings ("manufacturing delay," "demand increase"). The systemic question — *is the apparent competition in this drug's market real, or are the six "different" suppliers all filling vials in the same building?* — has no public answer, because **there is no public map from manufacturing site to marketed product.**

**The datasets:**

| Source | Why it hurts |
|---|---|
| **openFDA Drug Shortages** (2012–present, current + resolved, zipped JSON) | The outcome. Self-reported, so also the thing you get to audit |
| **NDC Directory** (~130k+ products, daily) | Free-text dosage strings, duplicate labelers, discontinued NDCs that never disappear |
| **DailyMed SPL full release (XML)** | **Tens of GB uncompressed.** This is where the establishment↔product link lives, when it lives at all |
| **DECRS** establishment registration (daily zips) | FEI, firm name, address, country, operation type — free-text names, **no stable key to NDC labeler codes** |
| **FDA inspection classifications + citations** (FEI-keyed) | The exposure for the causal arm; messy foreign firm names |
| **openFDA enforcement/recalls** | NDCs buried in free-text product descriptions — regex + fuzzy extraction |
| **Medicare Part B ASP + Part D PUFs** | Multi-GB. Your **independent availability signal** |
| **RxNorm / ATC** | The ingredient normalization you must build the real join key from |

**The entity resolution — two problems stacked, and this is the hardest thing in either pitch.** An FEI identifies a *site*; a labeler code identifies a *company*. There is no clean crosswalk. You must reconstruct `NDC → labeler → firm (string) → FEI (string + address)` **and** `NDC → ingredient + route + strength (parsed from free text) → molecule-form market`, so competing NDCs from different labelers collapse into one market. That means blocking, char-n-gram TF-IDF + cosine, Jaro-Winkler, address geocoding, and a Fellegi–Sunter probabilistic linkage (splink/dedupe) — scored against a **hand-labeled gold-standard sample** with published precision and recall.

Systemic missingness is built in: registration files show only *currently* registered sites (closed plants silently vanish — survivorship bias), foreign API manufacturers are thinly covered, and SPL establishment sections are inconsistently populated. **Coverage must be measured at M0, before pre-registration, because if it's too sparse the map isn't buildable** — and per your Sawtooth precedent, that measured ceiling is itself the publication.

**The techniques:**
- **Competing-risks survival:** time-to-resolution vs. time-to-permanent-discontinuation (Fine–Gray subdistribution hazards, Aalen–Johansen cumulative incidence), Cox with **time-varying covariates** so an inspection landing mid-shortage is modelled correctly, molecule-level frailty.
- **Predictive:** discrete-time hazard / gradient-boosted survival for P(shortage onset in next 90 days | market concentration, inspection history, price trajectory, recall history). Time-based splits, C-index, time-dependent AUC, calibration curves.
- **Causal:** staggered difference-in-differences (Callaway–Sant'Anna) around an **OAI inspection classification** → shortage onset for products made at that site, with never-inspected/NAI sites as controls. Event-study plot where the pre-trends are the falsification test. Negative control: same firm, *different* site.
- **Hypothesis testing:** HHI concentration vs. shortage onset via permutation test, because molecules are not independent observations.

**The Wow Factor:**
1. **The map itself is the artifact nobody has.** *"N% of drugs on the essential-medicines list trace to fewer than three physical facilities; M of those sit in a single country."*
2. **"Redundancy is fake."** Two labelers sharing a plant provide zero supply resilience. Quantifying *apparent competitors, one factory* is a genuinely new public number.
3. **"The shortage list is late."** Compare FDA-reported shortage start dates against the date Medicare utilization actually collapsed → publish the mean lag. That's a pure Downfall-style measurement-artifact finding, and it validates against data the FDA doesn't control.
4. **Deliverable:** a per-molecule **fragility score** with the threshold pre-registered before the map was built.

---

## My recommendation

**Build Blackstart.** Three reasons:

1. It hits every explicit requirement harder — genuinely multi-GB raw data, four keyless joins, survival analysis, hierarchical models, and a real causal identification strategy with placebo and sensitivity tests. Chokepoint is thinner on causal inference and its DiD arm depends on linkage quality you can't guarantee upfront.
2. Its failure mode is a finding. Chokepoint's failure mode — SPL establishment coverage too sparse to build the map — sinks the centerpiece and leaves you with a methods note. Blackstart's worst case is *"public data cannot answer this, here's the proof,"* which is a second Sawtooth.
3. The visual is unbeatable. An animated restoration map with the uncovered counties drawn as holes tells the entire story in one frame, to a stakeholder who reads nothing.

Chokepoint is the better *second* project, once Blackstart's linkage tooling exists — the entity-resolution code transfers directly.

**What I rejected and why:** CMS ownership-chain / private-equity entity resolution (excellent, but reuses Sawtooth's domain and would read as a sequel); PurpleAir vs. EPA monitor calibration (collapses into a sensor-calibration problem, not an analytics one); AIS maritime vessel resolution (100 GB+ — the engineering swamps the analysis); GTFS-RT transit reliability (you already have a project called Headway).

Say the word and I'll draft the `Blackstart_M0_Spec.md` — the coverage-model-first milestone whose only job is to establish, before anything is registered, whether the equity question is answerable at all.

Want this as a shareable pitch page instead of terminal text? I can publish it as an artifact in one pass.

**Sources:**
- [EAGLE-I Power Outage Data 2014–2022 (ORNL)](https://www.osti.gov/biblio/1975202)
- [A dataset of recorded electricity outages by United States county (Sci Data)](https://www.nature.com/articles/s41597-024-03095-5)
- [openFDA Drug Shortages API](https://open.fda.gov/apis/drug/drugshortages)
- [Current and Resolved Drug Shortages and Discontinuations Reported to FDA](https://healthdata.gov/FDA/Current-and-Resolved-Drug-Shortages-and-Discontinu/fnt4-gy9k)
- [Drug Establishments Current Registration Site (DECRS)](https://www.fda.gov/drugs/drug-approvals-and-databases/drug-establishments-current-registration-site)
- [National Drug Code Directory](https://www.fda.gov/drugs/drug-approvals-and-databases/national-drug-code-directory)

---

## Turn 2 — "start working on the blackstart"

Scaffolded at [Blackstart](Blackstart), committed, and the pipeline runs end to end. Here's what's real so far.

### Built

| | |
|---|---|
| `ingest/download.py` | Figshare fetch, md5-verified against the publisher's checksums, manifest recorded. **5 of 12 years down, still running** |
| `ingest/covariates.py` | Census SAIPE/PEP, USDA RUCC, EIA-861 territory + reliability + ownership → county panel |
| `ingest/build_store.py` | CSV → DuckDB, presence tables, schema checks |
| `analysis/coverage.py` | The M0 gate |

The archive is bigger than I pitched: **2014–2025, 11.6 GB, 12 years.**

### Measured on 43,013,005 observations (2014–2017)

**264 of 3,144 counties never appear in the outage record at all** — 8.3 million people. And **1.15% of the timeline has no observation from any county in America**; the longest single national blind spot runs **24.5 hours**, starting 2015-01-06.

The mechanism is not subtle. Logit of *does this county ever appear*, n=3,121, pseudo-R² 0.289:

| Term | Odds ratio | 95% CI | p |
|---|---|---|---|
| **Non-IOU share of utilities** | **0.003** | [0.001, 0.007] | 2.5e-35 |
| log₁₀ population | 2.854 | [1.976, 4.123] | 2.3e-08 |
| Rural-urban code | 0.831 | [0.759, 0.909] | 5.8e-05 |
| Income (per $1k) | 0.978 | [0.967, 0.989] | 1.4e-04 |

A county served entirely by co-ops and municipals has **0.3% the odds** of appearing as a comparable IOU county.

### The pitch broke on contact, as intended

I pitched "the poorest counties are invisible." **It's false.** Never-observed counties are not poorer — median income $61,013 vs $60,807, **p = 0.48**. They're smaller, more rural, and co-op-served. Conditional on those, richer counties are marginally *less* likely to be seen.

That reshapes the project rather than ending it: income is close to orthogonal to being observed, so an income effect inside the observed sample isn't manufactured by the sampling — but the observed sample is the investor-owned, more urban half of the country, and that restriction now belongs in the headline.

**The mechanism reproduces a number it was never fitted to.** Ownership comes from EIA-861 — different agency, mandatory filing, not a scrape. Against ORNL's own published state coverage: **Spearman ρ = −0.785, p = 1.5e-11, n = 50 states.**

### Three things found while building the joins

- **Connecticut abolished its counties.** Census PEP 2023 uses nine planning regions (09110–09190); EAGLE-I 2014 uses the eight old counties; EIA-861 2023 still files under old county *names*. A naive FIPS join silently drops 3.6 million people. SAIPE switches vintage between 2019 and 2022, so vintage-appropriate covariates are probably the clean fix — pending what EAGLE-I does in 2022+.
- **Alaska keeps re-cutting census areas** — EIA still reports `Valdez Cordova`, `Wrangell Petersburg`, and two more that no longer exist. One row names the county `Not Applicable`.
- **EIA's Sales_Ult_Cust covers only full-form filers** — 1,533 of 2,912 utilities. The 1,680 missing are overwhelmingly small co-ops, i.e. exactly the population under test. Using it alone would have biased the mechanism variable toward zero. Ownership now comes from Utility_Data + Short_Form + Frame, matching 100%.

Also worth noting: the EIA reliability file carries SAIDI **with and without major event days in adjacent columns**, so the second headline is measurable directly from the utilities' own filings.

### In flight

The download continues; a full 12-year rebuild is queued to fire automatically when it lands. Expect the coverage numbers to move — 8.4% never-observed is measured on the archive's four thinnest years, and the blueprint labels it as such, the same way Sawtooth's partial sample was labeled before national re-measurement.

Pre-registration comes after that rebuild, before any restoration time is computed.

*[Blueprint file sent]*

I'll pick this up when the archive finishes and the rebuild reports back.

---

## Turn 3 — "keep going once the download finishes"

*(Interstitial notes during work:)*

> Download's at 6 of 12. Let me use the time on the next hard problem — Storm Events (needed for M2 regardless) and the event segmentation, which is the real engineering.

> Filenames carry a creation-date suffix that varies by year, so they have to be discovered. First, a question that silently wrecks any storm join — what timezone is EAGLE-I in?

> Publisher states UTC, and the diurnal profile agrees — peak at 22Z, trough at 09Z, exactly where US evening outages land. Now the storm ingest.

> The split is perfectly clean, and it runs exactly along the fault line that matters.

> Zone expansion lifts placement from 60.6% to 92.2%. Let me check what's still unplaceable — if it's marine zones, it doesn't matter.

> The sparse format is the crux: a county with no row either had no outage *or* wasn't being watched. Let me build the store that lets me tell those apart.

> Two things worth pinning down: Roane and Clay WV are the real June 2016 floods, but Clay shows more customers out than the county has customers.

> The MCC customer file is badly broken for a subset of counties — Buena Vista, VA is listed as having **one** electricity customer. Let me quantify it properly.

> MCC lists Durham County, NC — population 336,892 — as having 6,008 electricity customers. Let me run the parameter sweep while I check the download.

*(Main report:)*

Major results landed while the archive downloads. Here's where it stands.

### The second headline is done, and it needed no modelling at all

EIA Form 861 asks utilities for SAIDI **with and without major event days, in adjacent columns**, and they fill in both. So this is arithmetic on 8,922 utility-year filings from 1,069 utilities, 2014–2023, covering 129–151 million customers.

| Year | With MED | Without | Hidden | Share |
|---:|---:|---:|---:|---:|
| 2014 | 222.2 | 108.5 | 113.7 | 51.2% |
| 2016 | 253.1 | 117.0 | 136.1 | 53.8% |
| 2017 | 480.3 | 114.5 | 365.8 | **76.2%** |
| 2020 | 498.3 | 119.2 | 379.1 | **76.1%** |
| 2023 | 343.5 | 118.4 | 225.1 | 65.5% |

**The exclusion removes 45–76% of all recorded outage time, every year, for a decade.**

The real finding is in the columns. *Without MED*: 108, 113, 117, 114, 117, 119, 119, 121, 125, 118 — it barely moves. *With MED*: 222, 207, 253, 480, 350, 287, 498, 443, 339, 343 — it doubles and halves.

**Every scrap of year-to-year variation in American electricity reliability lives inside the excluded days.** The published metric isn't just incomplete — it is stable *because* the variation was removed, and the variation is the part that hurts people.

The tail: Navasota Valley Electric Coop (TX) hid **21.6 days per customer** in 2021 — Uri. Lee County Electric Coop (FL, 237k customers) hid 9.2 days in 2022 — Ian. 32.4% of all utility-years hide more than half their outage time.

### The sweep de-risks the whole project

27 defensible parameter sets for event segmentation:

| | Min | Max | Ratio |
|---|---|---|---|
| Events counted | 91,603 | 1,155,268 | **12.6×** |
| Median duration | 1.75 h | 2.00 h | **1.14×** |

How many outages exist is almost entirely an artifact of the threshold. **How long the typical one lasts is not.** Since Blackstart's outcome is a duration, the central quantity survives choices that would have destroyed a count-based claim. The pre-registration will require the headline to hold across all 27.

### Also done

- **Storm panel complete** — 771,302 events, 118,189 episodes, 2014–2025. Zone expansion lifts county placement from 57.1% to 93.3%.
- **Denominator rebuilt** from EIA-861 and checked: Spearman 0.921 against MCC where MCC is credible, but only 43.8% agree within ±25%. So it repairs rather than replaces — MCC for 3,037 counties, allocation for 92, population-scaled for 15, with the rule recorded per county.

**One bug worth flagging:** the reliability sheet's header geometry changes in 2021 — pre-2021 puts the MED qualifier in the metric row, post-2021 in a merged banner. My first parser keyed off banner position, which silently split the panel into disjoint columns and threw away 2014–2020. It looked like a clean 3-year result. Column names are now derived from stacked header text plus block order, verified identical across all four layout eras.

### Still running

Archive at 8 of 12 years (2022 downloading, ~4.5 GB left). The full 12-year rebuild of the store and the coverage gate is queued to fire automatically when it lands — that's what closes M0 and unlocks the pre-registration.

---

## Turn 4 — archive completed (M0 close)

**M0 is complete and the pre-registration is committed.** The full archive is in: 249,316,543 observations, 2014–2025, every file md5-verified.

### The gate result, in one table

Counties grouped by how much of the 134-month panel they appear in:

| Band | Counties | Population | Median income | Non-IOU share |
|---|---:|---:|---:|---:|
| Never | 44 | 330,783 | $62,950 | **1.00** |
| Under 25% | 51 | 596,047 | $60,328 | **1.00** |
| 25–75% | 370 | 19,194,750 | $60,858 | 0.80 |
| 75–99% | 1,212 | 97,481,067 | $61,275 | 0.67 |
| 99–100% | 1,444 | 212,464,110 | $60,324 | 0.67 |

**The income column doesn't move. The ownership column moves monotonically.** Coverage in America's only national outage archive is graded by who owns the wires and not at all by how rich the county is — non-IOU share OR 0.057 [0.038, 0.087], p = 1.5e-41.

**The gate passes**, because the missingness is orthogonal to the exposure the equity claim rests on. Two conditions now bind: condition on ownership and size with the coverage weight as an IPW, and state plainly that the finding generalises to investor-owned, more urban America.

### Three corrections the full archive forced

**The blueprint was wrong by a factor of 24.** It reported 264 counties and 8.3M people never observed, from 2014–2017. The truth is **50 counties and 348,001 people** — EAGLE-I's collection grew from 2,152 counties in 2014 to 3,076 in 2025, so the early years measure the programme's infancy, not a defect. The honest number is the middle one: **465 counties, 20.1M people, present for under 75% of the panel.**

**"Ever observed" was the wrong outcome.** With only 50 positives the logit is near-separated — intercept CI spanning five orders of magnitude. Replaced with a fractional logit on share-of-panel-observed, which is both better powered and the quantity that actually matters: a county entering in 2019 is missing for Harvey, Irma and Maria no matter how well it's covered today.

**Three schemas in one archive.** 2023 renames the outage column to `sum`; 2024 adds a `total_customers` column. The typed reader crashed on 2023 — the right failure. A forgiving reader would have produced a year of nulls and carried on.

### Two findings nobody has published

**The archive is missing New Year's Eve, eight years running.** Files for 2014–2021 all stop at `12-31 00:00:00`; 2022 onward run to `23:45`. That single truncation is ~39% of every national blind spot. Anyone computing annual outage totals from these files is missing a public holiday with heavy residential load, eight times over.

**EAGLE-I switches Connecticut's geography mid-2025 and overlaps itself.** On 2025-05-29 both the old counties and the new planning regions are fully live — 313 rows against 166. The crosswalk can't be applied per year; a single archive year holds two incompatible geographies, so it has to be applied per timestamp.

### The pre-registration

Three robustness requirements are binding, not advisory: the result must survive **all 27 segmentation parameter sets**, **all three storm-join windows**, and **both readings of the daylight-saving ambiguity** that touches 65.6% of storm events. Any of them flipping the sign means there is no finding.

Four outcomes are defined in advance — positive, null, underpowered, unanswerable — with power computed before the model is fitted, so a null can't be relabelled as an underpowered shrug. Manski bounds spanning 1.0 after coverage weighting is itself a publishable result.

Next is M1: build the event table on all twelve years at the registered parameters, then the storm join.

---

## Turn 5 — "keep going with M1"

M1's event table is built and the amendments are on the record. The 27-set sweep is running against 249M rows — 6 done, and it's confirming the earlier result.

### The event table

**1,267,451 events across 3,042 counties**, 2014–2025. After the registered exclusions and the amended monitoring rule:

| Step | Events | Removed |
|---|---:|---:|
| All constructed | 1,267,451 | |
| 2015 onward | 1,259,297 | 8,154 |
| Not a territory | 1,245,829 | 13,468 |
| Not in the CT overlap | 1,245,811 | 18 |
| Monitoring brackets the event | 1,241,614 | 4,197 |
| **Restoration corroborated** | **1,241,126** | 488 |

**1,241,126 eligible events across 3,020 counties.** Restoration from peak: median 1.0 h, p90 5.0 h, p99 29.5 h. Right-censored 0.236%, left-truncated 3,171.

### Two amendments, both because I got something wrong

**Amendment 1: the registered monitoring rule wasn't measurable.** I wrote that events are admitted only where the county is "observed for the entire calendar month." But EAGLE-I writes a row only when someone is out — a county with power all month is byte-for-byte identical to a county nobody watched. That rule can't be evaluated, and reinterpreting it quietly after seeing the data is exactly the failure the pre-registration exists to prevent.

Replaced with two rules that *are* measurable: monitoring that **brackets** the event month, and the county **reappearing within 30 days** after the event ends. The second is the one that matters — a county that stops being scraped mid-outage produces an event that looks restored when it was only abandoned, and nothing else in the pipeline would catch it. Together they remove 0.38%.

This is usable because blank months are rare where coverage is good: among the 1,611 counties present in ≥130 of 134 months, the mean blank count is **0.38 months**.

**Amendment 2: the outcome has a floor at the grid resolution.** 8.16% of eligible events restore within one 15-minute tick of their peak; 22.17% within one tick or less. Those aren't zero-duration events — they're below the measurement resolution, and they enter M3 interval-censored in (0, 15] minutes.

The floor thins exactly as it should with severity: restricting to events peaking above 5% of county customers drops it from 8.16% to 5.51%, while the tail beyond three days grows from 0.26% to 1.42%. So the storm join should thin it further — **stated in advance so it can be reported as met or not**, rather than assumed.

### Sweep, in progress

| Set | Events | Median span | Median restore | Floor |
|---|---:|---:|---:|---:|
| gap=1, min=10, frac=0.0 | 5,689,892 | 2.00 h | 1.25 h | 5.33% |
| gap=1, min=10, frac=0.005 | 1,338,743 | 1.75 h | 1.00 h | 8.07% |
| gap=1, min=25, frac=0.0 | 4,035,176 | 2.00 h | 1.25 h | 6.75% |
| gap=1, min=25, frac=0.02 | 532,668 | 1.75 h | 1.00 h | 9.26% |

Six of 27 in: events span **10.7×** so far while median restoration sits between **1.00 and 1.25 h**. The 2014–2017 finding is replicating on the full archive — the analyst's threshold controls how many outages you count and barely touches how long they last.

One thing worth flagging early: the pre-registration specifies **reanalysis** wind and ice for storm severity, and ERA5 requires a CDS API key you'd have to register for. The keyless alternative is NOAA's ISD hourly station data, which trades an API signup for a spatial interpolation problem. That's a real choice for M2 — I'll come back to it with a recommendation once the sweep lands.

---

## Turn 6 — sweep complete, M1 closed

**M1 is complete.** The sweep finished on the full archive and the result is the one the whole project needed.

### The sweep, 27 parameter sets, 249 million observations

| | Min | Max | Ratio |
|---|---:|---:|---:|
| **Events counted** | 469,400 | 5,689,892 | **12.12×** |
| Median span | 1.75 h | 2.25 h | 1.29× |
| **Median restoration from peak** | **1.00 h** | **1.25 h** | **1.25×** |
| p90 restoration | 4.75 h | 6.00 h | 1.26× |
| Censoring rate | 0.46% | 0.50% | 1.09× |

Every single one of the 27 sets returns a median restoration of either 1.00 or 1.25 hours. A **twelve-fold** swing in how many outages you believe exist moves the typical duration by 25%, and moves the censoring rate essentially not at all.

That's the finding that makes Blackstart askable. A project asking *"which counties have more outages"* would be unsalvageable on this data — the answer is whatever its author picked for a threshold. *"Where does restoration take longer"* is a question the data can actually carry.

### The storm join runs

| Window / clock | Matched | % eligible | Episodes | Median | p90 |
|---|---:|---:|---:|---:|---:|
| **±6/+24 std (primary)** | **263,118** | **21.2%** | 51,538 | 1.50 h | 11.25 h |
| ±6/+24 dst | 262,908 | 21.2% | 51,549 | 1.50 h | 11.25 h |
| ±3/+12 std | 237,276 | 19.1% | 48,327 | 1.50 h | 12.25 h |
| ±12/+48 std | 298,860 | 24.1% | 55,250 | 1.25 h | 10.00 h |

**One of the three binding robustness requirements is now retired.** The daylight-saving ambiguity affects 65.6% of the storm panel and was a live threat. Shifting every affected event by a full hour changes the matched sample by **210 events out of 263,118 — 0.08%** — and leaves median and p90 identical to two decimals. Met by a margin that makes it boring, which is the best a robustness check can do.

**Amendment 2's advance prediction: met.** The join thins the grid-floor mass from 8.16% to 7.86%, and more meaningfully lifts median restoration from 1.0 → 1.5 h and p90 from 5.0 → 11.25 h. Storm-linked outages are substantively longer than blue-sky ones, as they must be.

Only 21.2% of events match a storm — the other 79% are equipment failures, vehicles, animals, planned work. That isn't loss; the pre-registration already designates them as the **negative-control population**, where income must *not* predict duration through storm response.

### Next, and the one thing I'm watching

M2 needs severity attached. ERA5 access is live and the county overlay is built, but I flagged a real problem: the probe over Iowa on the day of the 2020 derecho returned 53 km/h against measured gusts above 200 km/h. A 28 km grid cell cannot resolve a derecho core.

So before fitting anything on it, I'll validate ERA5 gusts against Storm Events' own `MAGNITUDE` on the ~49% of events that report one. If ERA5 understates convective wind in a patterned way — which I expect — that goes in FINDINGS, and if it changes the design, into a third amendment. Under-controlling for thunderstorm severity would push exactly the residual I care about into the coefficients I care about.

---

## Turn 7 — CDS registration help

*(Guidance on the CDS profile form, licence acceptance, and `.cdsapirc` setup. Key points:)*

That empty "Your requests" page is normal — it just means you haven't submitted any data requests yet. Nothing's wrong.

| Field | What to pick |
|---|---|
| **Country** | Wherever you actually are |
| **Affiliation** | "Other" (or "Individual" / "Private citizen" if offered) |
| **Organisation** | Optional. Leave blank, or "Independent" |
| **Thematic activities** | **Energy** — and add *Disaster risk reduction* / *Climate* if multi-select |
| **Activity sectors** | **Energy**, or *Research and academia* |

**Don't paste the key to me.** Correcting what I said last message — I offered to write the file from a key you paste. Better that I never see it.

You don't need to fill that form in at all — it's only for manual downloads through the website. My script makes the request over the API. The **only** thing needed from that page is the licence.

To answer what you asked: the script requests `frequency: 1_hourly` — the daily maximum is computed from all 24 hourly values. 3- or 6-hourly would compute the daily max from only 8 or 4 samples a day and would systematically *understate* peak gusts, which for this project is the wrong direction to be wrong in.

---

## Turn 8 — "is this safe or not?"

**Good news: your token is valid.** That request reached CDS and authenticated — it was refused purely on the licence.

### Your question — straight answer: yes, this is safe and legal

Nothing here is a grey area. Point by point:

**Every dataset is published for exactly this use.** EAGLE-I is released by Oak Ridge National Laboratory on Figshare with a DOI and a peer-reviewed paper describing it. EIA-861, Census SAIPE/PEP, USDA ERS and NOAA Storm Events are US federal public data. ERA5 is Copernicus open data under CC-BY — the licence you just accepted.

**There is no personal data anywhere in this project.** Every number is a county-level count or a utility-level federal filing. No names, no addresses, no households, no individuals. "Customers out" is a count, not a list of people.

**Nothing leaves your machine.** Data flows one direction only: public servers → your disk. Nothing is uploaded, transmitted, or shared. The ~12 GB sitting in `data/raw` is a copy of files anyone can download.

**Nothing was bypassed.** You registered an account honestly and accepted the terms. That 403 error we hit earlier *was the system working correctly* — and we fixed it by complying with the licence, not by routing around it.

**Your token stayed yours.** That's why I refused to let you paste it to me and had you use Notepad instead.

### The one real obligation

If you publish this, you must **attribute the sources** — that's what CC-BY means.

### One technical caveat worth logging

That probe returned a peak of **53 km/h** over central Iowa on 10 August 2020 — the day of the Midwest derecho, which produced measured gusts above 200 km/h.

ERA5 didn't get it wrong exactly — a 28 km grid cell physically cannot resolve a derecho's damaging core. But it means the severity covariate will **systematically understate convective wind** while representing winter storms and synoptic wind far better.

That matters because it's a *control* variable: if severity is understated for thunderstorm events, the model under-controls for them, and any residual difference gets attributed to the covariates I actually care about.

---

## Turn 9 — "everything must be free"

Understood, and yes — every single thing in this project is free, with no card on file anywhere.

| | Cost |
|---|---|
| EAGLE-I outage archive (ORNL/Figshare) | Free, no account |
| EIA-861 utility filings | Free, no account |
| Census SAIPE / PEP / boundary files | Free, no account |
| USDA ERS rurality codes | Free, no account |
| NOAA Storm Events + NWS zone file | Free, no account |
| **Copernicus ERA5** | **Free account, free data** — the only signup, and there is no paid tier to fall into |
| Python, DuckDB, pandas, geopandas, statsmodels, lifelines | Open source |

**Total: $0.** CDS limits you by **queue time**, not money.

### The one resource that isn't free is your disk

About **16 GB total**, against 109 GB free. This is also exactly why I chose ERA5 *daily* statistics over hourly — hourly would have been ~28 GB for the same variables.

### And the eventual site

Your other projects deploy to Vercel's free tier, and Blackstart will do the same — a static export with the results precomputed into JSON. No database hosting, no server, no runtime bill.

If I ever hit a point where the genuinely better option costs money, I'll tell you what the free alternative gives up rather than recommending the paid one.

---

## Turn 10 — "validate ERA5 against Storm Events magnitude"

**The validation was worth doing.** ERA5 fails at the job I assumed it would do, and succeeds at the job the model actually needs — but I only found that by checking.

### Finding 1: it cannot rank intensity, and the failure is *inverted*

Against measured anemometer gusts (n = 2,561): **r = −0.054**.

| Reported | n | ERA5 | Ratio |
|---|---:|---:|---:|
| <40 kt | 130 | 20.0 m/s | 1.03 |
| 50–60 kt | 1,467 | 18.2 | 0.65 |
| **70 kt+** | 175 | **17.5** | **0.41** |

Reported intensity rises **122%**; ERA5 **falls 13%**.

I ruled out two explanations before blaming ERA5. Switching from area-weighted county mean to county cell-max — a fairer match to a point report — moved r only to +0.035, so **my aggregation wasn't the problem**. And my stated hypothesis, that ERA5 would handle synoptic High Wind well and convective Thunderstorm Wind badly, was **wrong**: High Wind is the worse of the two (−0.151 vs +0.157).

The physical reading: a reported magnitude is a *point* extreme, and the more extreme it is the smaller the structure producing it — so a 28 km cell averages away most of exactly the events that report highest.

### Finding 2: it detects storm days, and best where it matters most

| Period | County-days | Storm | Calm | AUC | Cohen's d |
|---|---:|---:|---:|---:|---:|
| **January 2020** | 96,627 | 21.25 m/s | 10.97 | **0.949** | **2.43** |
| **February 2020** | 90,393 | 20.29 | 11.36 | **0.926** | 2.14 |
| June 2020 | 93,510 | 14.22 | 10.86 | 0.686 | 0.74 |

A 28 km cell resolves a 500 km winter system and cannot resolve a 5 km thunderstorm outflow. **And winter is when ice and wind produce the multi-day restorations this project is about.**

### Amendment 3

Severity now enters as an **ordinal county-relative percentile** (15 m/s is routine in Wyoming, remarkable in Alabama — the percentile form keeps AUC 0.778 vs 0.788 while removing that confound), **interacted with storm class**, with measured `MG` magnitude as a complementary control since it's near-orthogonal to ERA5. And explicitly: **no claim that convective severity is fully controlled**, with a synoptic-season robustness check where AUC is 0.93–0.95.

### Two practical notes

**Running this on three months instead of after the full fetch saved ~19 hours** of queue time to reach the same conclusion.

**I was also wrong about request shape.** I'd "optimised" to per-year requests; measured, one month takes 8m 24s and one year was still queued at 25 minutes — the daily-statistics product is derived on demand, so cost scales with period and queue position isn't the constraint. Reverted to monthly.

---

## Turn 11 — effective sample analysis

### 75.66% survives

Of 260,268 matched events with county income, across 50,910 episodes:

| Counties per episode | Episodes | Events | % |
|---|---:|---:|---:|
| **1 county** — no contrast possible | 23,485 | 31,745 | **12.20** |
| 2–4 | 18,261 | 72,107 | 27.70 |
| 5–9 | 6,353 | 69,250 | 26.61 |
| 10–24 | 2,584 | 70,365 | 27.04 |
| 25–99 | 227 | 16,801 | 6.46 |

| Multi-county, income spread | Episodes | Events | % |
|---|---:|---:|---:|
| **All one quartile** — absorbed by the fixed effect | 7,255 | 31,607 | **12.14** |
| Spans 2 quartiles | 12,029 | 66,827 | 25.68 |
| Spans 3 | 5,923 | 73,303 | 28.16 |
| Spans all 4 | 2,218 | 56,786 | 21.82 |

**Identifying set: 196,916 events across 20,170 episodes.** Episodes spanning Q1 and Q4 — the contrast the estimand is literally stated in — carry 76,717 events across 4,261 episodes.

### The concentration check is the part that mattered

This was the real trap: a shrunken sample is survivable, but a sample where a few freak storms carry everything produces a confident coefficient resting on nothing.

| | |
|---|---|
| Largest single episode | **0.24%** of identifying events |
| Top 100 episodes | 7.26% |
| **Episodes to reach 50% of the weight** | **3,050** |
| Episodes to reach 90% | 13,127 |
| Gini | 0.511 |

It takes **three thousand storms** to account for half the evidence. Nothing is concentrated.

### And the fixed effects leave room to work

| | |
|---|---|
| Income SD, all matched counties | $17,248 |
| Income SD **within** episode | **$10,809** |
| **Variance surviving the fixed effects** | **39.3%** |
| Median within-episode income range | $19,533 |

National quartile cuts are $52,476 / $60,833 / $70,598 — so the median identifying episode spans roughly a **full quartile** of income internally. That's a real contrast, not a sliver.

**One restriction to record:** the 24% that drops out isn't random — it's single-county and uniform-income episodes, which are smaller, more local storms. So the eventual finding generalises to **geographically widespread storms**. That joins the investor-owned restriction in the headline, not the appendix.

---

## Turn 12 — site data export

### Export is ready

Three files in `web/public/data/`:

| File | Size | Gzipped |
|---|---:|---:|
| `coverage.json` | 187 KB | **57 KB** |
| `counties.topo.json` | 1,121 KB | **346 KB** |
| `counties.geo.json` | 2,690 KB | — |

**Shape of `coverage.json`** — column-oriented, so field names appear once rather than 3,144 times:

```json
{
  "meta": { "panel_months": 134, "never_observed": 50,
            "income_quartile_cuts": [52476, 60833, 70598], ... },
  "fields": ["share","months","income","noniou","pop","rucc","st","name"],
  "counties": {
    "01001": [1.0, 134, 70148, 0.6667, 60342, 2, "AL", "Autauga County"]
  }
}
```

**Three things to know when you wire it up:**

- **`null` is not zero.** 22 counties have no `noniou` value. Rendering them as 0.0 would shade them as "no cooperatives here," which is precisely the failure this project is about.
- **TopoJSON over GeoJSON** — county borders are shared between neighbours, so TopoJSON stores each once. It's 2.4× smaller before gzip.
- **Connecticut ships as the nine planning regions**, not the eight old counties, with reconciled coverage. Don't merge in an older county file or you'll draw the state twice.

### Building the map found two real bugs

**Connecticut was drawn as a hole and isn't one.** The coverage panel carried only the planning regions, which EAGLE-I reports for **8 of 134 months** — while the state was actually observed for **124–127** under the old county codes. That is the exact naive FIPS join I warned about in FINDINGS §7, written by me, three sections later. There's now a sourced crosswalk reconciling superseded geographies. Ten counties reconciled; CT went 8 → 133 months.

**The `st` field was mislabelling states.** It took the first two letters of the state *name* — Connecticut became "CO", Alaska "AL", Kansas "KA". Now from the SAIPE postal abbreviation; all 51 codes validate. That one would have been invisible until someone filtered your map by state.

**Still open, documented, exported as null:** 22 counties have no ownership mix because EIA-861 files Connecticut and legacy Alaska under names the FIPS resolver can't match, so they drop from both coverage models (n = 3,121 of 3,144).

---

## Turn 13 — invariant test suite

**Suite is green at 27 passed — but it failed twice on the first run, and both were real bugs.**

### What the tests caught

**Copper River was recorded as never observed.** It was carved out of Valdez-Cordova in 2019 and has never appeared in EAGLE-I under its own code `02066` — but it was watched for every month Valdez-Cordova was. My `reconcile_geography` could only *update* counties already in the presence table, so it silently skipped the one case that most needed crediting. **Never-observed counties: 50 → 49.**

**Five West Texas counties came out of the denominator repair at 0.0105 customers per person** — Brewster, Jeff Davis, Presidio, Reeves, Terrell. The ratio was *identical* across all five, which is the signature of one utility's small customer total being spread proportionally across a service territory it barely reaches. Population-weighted allocation isn't automatically better than the value it replaces. The repair now validates against the same plausibility band it was built to restore and falls through to population-scaled when it fails: **16 allocations rejected**, sources now 3,037 MCC / 76 allocated / 31 population-scaled.

### What the 27 tests lock down

| Area | Locked |
|---|---|
| **Store** | 15-min grid holds; unique `(fips, ts)` across 249M rows; 5-digit FIPS; all 12 years loaded — including 2023's renamed column and 2024's extra one |
| **Geography** | CT double-count window still present in raw *and* still excluded downstream; superseded-geography crosswalk actually applied; CT planning regions carry >100 months, not 8 |
| **Denominator** | Every county traceable to the rule that produced it; no broken-MCC county passes through unrepaired; repairs land in the plausible band |
| **Events** | Durations on the 15-min grid; peak inside the event; no territories or 2014; censored events flagged, not dropped |
| **Storm join** | Every matched event inside the registered ±6/+24h window; exactly one episode per event |
| **Export** | Row length matches the field header; nulls stay null; all 51 postal codes valid; superseded CT counties absent |

One test deserves a note: `test_connecticut_reports_under_both_geographies_in_the_overlap` asserts the defect **still exists in the raw archive**. If ORNL reissues the data with the overlap cleaned up, that test fails — which is correct behaviour, because it means the exclusion should be revisited rather than left in place forever.

### Background status

**Fetches: 24 gust + 19 temp months done.** I have to flag a failure of mine here — the chaining didn't work. My `wait_for_quiet` check looks for an in-flight `.part` file, found none in the gap between two downloads, and started the ice fetch concurrently anyway. Both are progressing and CDS is absorbing it, so I'm leaving them alone rather than restarting. A lock file is the right fix next time.

---

## Turn 14 — M3 simulation results

Simulation's done, and the confounded version is decisive.

### M3 simulation — final results

Planted HR = 0.85 · 40 replications × ~1,614 events · episode baselines now correlated with episode income

| Estimator | Mean HR | Bias | Bias % | SD |
|---|---:|---:|---:|---:|
| Stratified Cox, **exact times** | 0.8185 | −0.0315 | −3.70% | 0.0859 |
| Stratified Cox, **15-min grid** | 0.8245 | −0.0255 | **−3.00%** | 0.0775 |
| **UNstratified Cox** *(wrong by construction)* | 0.4627 | −0.3873 | **−45.57%** | **0.0299** |

**1. The 15-minute grid does not bias the estimate.** Exact times −3.70%, gridded −3.00%. The grid moves the HR by 0.006 against a replication SD of 0.078 — an order of magnitude smaller than the noise. Amendment 2's concern is now answered under confounding, not just in the clean case.

**2. Stratification is doing enormous work.** Dropping it produces HR 0.4627 against a truth of 0.85 — a **45.6% error**. And look at its SD: **0.0299, the smallest of the three.** The wrong model is the *most confident* one. It would report a tight interval around a badly wrong answer, and nothing in the output would look suspicious. That is exactly the failure the design stratifies to avoid, and now it's demonstrated rather than asserted.

**3. Fine–Gray returns sHR 0.6372**, as it should — a subdistribution hazard ratio is a different estimand from the planted cause-specific one, and expecting 0.85 back was my error in the earlier comparison, not the model's.

**4. CI coverage improved to 92.5%** on the gridded fit (from 90.0%) once utility clustering entered the standard errors. Continuous sits at 87.5%; with 40 reps the Monte Carlo SE on coverage is ~3.4pp, so 92.5% is within a standard error of nominal and 87.5% is about two below.

### One thing I want to flag, carefully

The residual −3.0% is **not** attenuation toward the null. HR 0.8245 against a truth of 0.85 is *further* from 1.0 — the estimator slightly **exaggerates** the effect.

That direction matters, because §6 declares a positive result at HR ≤ 0.90. A systematic 3% exaggeration means a true effect of 0.925 could be reported as ~0.897 and cross the threshold.

But I don't want to amend on this yet: the bias is **2.1 SE** at 40 replications — suggestive, not established. Before touching the decision threshold I'd want ~200 replications to pin down whether it's real and how large. If it holds, the clean fix is requiring the CI *upper bound* ≤ 0.90 rather than the point estimate, which is strictly more conservative.

### Where things stand

| | |
|---|---|
| **M0** | Complete — gate passed, scope restricted and stated |
| **M1** | Complete — 1,241,126 eligible events, sweep says duration is stable |
| **M2** | Join done; severity fetching |
| **M3** | Estimators validated on synthetic data; not yet run on anything real |
| **Tests** | 27 invariants, green |
| **Fetches** | ERA5 gust + temp running, precip chained |

**Nothing has yet regressed a restoration time on income.** That line stays true until severity lands and the pre-registration's conditions are all satisfied — which is the point.

---

## Turn 15 — priority list: 200 reps, severity pipeline, negative-control export

All three done. Two ran clean; on the third I made a judgement call you should overrule if you disagree.

### 1. 200-rep simulation — running

~3 hours in the background. If the −3.00% holds at 200 reps, I'll draft Amendment 4 requiring the CI upper bound ≤ 0.90. Green light noted.

### 2. Severity pipeline — written and smoke-tested

`analysis/attach_severity.py` implements Amendment 3 rather than deferring it to the model:

- **Ordinal county-relative percentile bands** (`p0-50`, `p50-80`, `p80-95`, `p95-99`, `p99+`) — tested on the 3-month sample and banding correctly.
- **Storm class carried as a column** so the interaction is available downstream.
- **Ice named honestly** — `freezing_precip_mm`, not "ice accretion", because ERA5 single levels has no precipitation-type field and a proxy should say so.
- **Degrades gracefully** — wind alone now, wind+ice when the fetches land — and every output records which fields were available, so a partial severity measure can never be mistaken for a complete one.

It'll run against the full panel the moment the fetches finish.

### 3. Negative control — I stopped short, deliberately

**I did not compute the income-stratified cells, and I'd like you to confirm that's what you want.**

The negative control *is* an income-against-duration association. Computing it now means knowing part of the answer before the primary model exists, and then choosing how to present the primary in light of it. That's the failure the pre-registration exists to prevent — and it would be a strange thing to commit while building the chart that advertises the project's rigour.

So the export ships in two halves:

- **Real now** — populations, marginal duration distributions, censoring rates, county counts. Exposure-side only.
- **`"status": "pending_m3"`** — every income-stratified cell present with the right keys and a `null` value.

You can build the entire component against the final schema and the numbers drop in when M3 runs. `--unlock` computes them, so that step is one deliberate command rather than an accident, and the output records it was used.

**The exposure-side contrast is already strong enough to scaffold against, and involves no income at all:**

| Bucket | Storm % | Blue-sky % |
|---|---:|---:|
| under 1h | 37.11 | 45.19 |
| 1-2h | 21.65 | 26.14 |
| 2-4h | 17.24 | 17.71 |
| 4-8h | 10.71 | 7.92 |
| 8–24h | 8.49 | 2.61 |
| 1–3d | **3.79** | **0.37** |
| **over 3d** | **1.01** | **0.06** |

| | Storm | Blue-sky |
|---|---:|---:|
| Events | 263,118 | 978,008 |
| Counties | 2,996 | 3,013 |
| Median restoration | 1.5 h | 1.0 h |
| p90 | 11.25 h | 4.0 h |
| p99 | 72.5 h | 15.25 h |
| Mean | 5.431 h | 1.964 h |
| Right-censored | 0.238% | 0.236% |
| **Customer-hours** | **6.14 bn** | 2.46 bn |

**Storms are 21% of events and 71% of all customer-hours lost.** Outages over three days are **17× more likely** in the storm population. That's a real headline for the component on its own, and it's clean.

If you'd rather I unlock it now, say so and I will — it's your project and one command. My recommendation is to hold until M3, because "we computed the falsification test only after fitting the primary" is a sentence worth being able to write.

**Fetches:** 23 gust + 21 temp months aggregated, still churning.
