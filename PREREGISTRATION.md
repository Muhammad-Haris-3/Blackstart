# Blackstart — Pre-registration v1.0

**Committed 2026-09-02, before any restoration time has been computed, before
any storm has been joined to any outage, and before any outcome has been
regressed on income.**

This document fixes the estimand, the sample, the model, the decision
thresholds and the failure conditions. Everything below was written while the
event table existed only as a parameter sweep with no covariates attached. If
any of it changes, the change is a numbered amendment with the reason recorded
and this version retained in git history.

---

## 0. What was known when this was written

The credibility of everything below depends on being exact about this.

**Known — the exposure and coverage distributions, separately:**

- 249,316,543 observations, 3,113 counties, 2014-11-01 to 2025-12-31.
- Coverage: 50 counties never observed; 465 counties (20.1M people) present for
  under 75% of the 134-month panel; coverage graded by utility ownership
  (fractional logit OR 0.057, CI [0.038, 0.087]) and flat in income (median
  income $60,324–$62,950 across every coverage band).
- 1,947 of 391,568 stamps unobserved nationally; New Year's Eve absent
  2014–2021.
- Event segmentation at 27 parameter sets, 2014–2017 only: event counts vary
  12.6×, median duration 1.75–2.00 h (1.14×). Censoring by collection gap
  1.74% at defaults.
- Storm Events: 771,302 events, 118,189 episodes, 93.3% placed on counties.
- EIA-861: the major-event-day exclusion removes 45–76% of reported outage time
  per year, 2014–2023. This is a finding about *reported* reliability and
  involves no EAGLE-I data.
- MCC.csv unusable as a denominator for 83 counties (8.0M people); repaired
  denominator built and validated.

**Not known — nothing below has been looked at:**

- Any association, of any kind, between any restoration time and income,
  poverty, rurality, ownership, or any other county characteristic.
- Any event-level join between a storm and an outage.
- Any survival curve, hazard ratio, coefficient or cross-tabulation of duration
  against any covariate.

The event durations described above are pooled marginal distributions. Their
joint distribution with anything else is unexamined.

---

## 1. The estimand

**Among counties hit by the same storm episode, with comparable measured storm
severity and comparable utility ownership, does time-to-restoration differ by
county median household income?**

Estimand: the difference in median time-to-restoration between the lowest and
highest income quartile of counties, within storm episode, expressed in hours
and as an acceleration factor.

This is a *within-storm* comparison by construction. The alternative — comparing
counties across different storms — is not the question and will not be reported
as if it were.

## 2. Sample

Included:

- County-events constructed by `analysis/events.py` at the primary parameter
  set (§3), 2015–2025. **2014 is excluded**: the archive begins 1 November 2014
  and two months is not a year.
- Only county-events whose county is observed in EAGLE-I for the **entire
  calendar month** containing the event. A county that enters the record
  mid-storm has an unknowable start.
- Only county-events matched to a storm episode under §4.

Excluded, with the exclusion counted and reported:

- Counties never observed, and county-months outside a county's observed window.
- Puerto Rico, Guam, American Samoa and the Northern Mariana Islands: coverage
  history shows 0% or step-change coverage, and no defensible denominator.
- Connecticut for 2025-05-29 to 2025-06-02, where two geographies are live at
  once. Connecticut otherwise enters under the per-timestamp crosswalk.

## 3. Event construction

Primary parameter set, fixed here:

| Parameter | Value |
|---|---|
| `min_customers` | 25 |
| `min_frac_customers` | 0.005 (0.5% of the repaired denominator) |
| `gap_tolerance_ticks` | 2 (30 minutes) |
| `min_duration_ticks` | 2 (30 minutes) |

Outcome: **`restore_hours_from_peak`** — hours from the tick of peak customers
out to the last tick above the floor. Peak-referenced rather than
start-referenced because the start of an outage is contaminated by the storm
still arriving, while the peak is the moment restoration begins.

Censoring, all three kinds carried into the model rather than dropped:

- **Right-censored** where the event's last tick precedes a collection gap or
  the end of the archive.
- **Left-truncated** where the event's first tick follows a collection gap.
- **Interval-censored at 15 minutes** for every event, because the grid is.

**Robustness requirement: the primary result must hold in sign and significance
across all 27 parameter sets in the sweep.** If it does not, there is no
finding, and the sweep table is published in place of the estimate.

## 4. Storm join

- A county-event is matched to a storm episode if the county appears in that
  episode's placed-county set (§ zone expansion) and the event's peak tick falls
  within **[episode begin − 6 h, episode end + 24 h]** in UTC.
- The window is fixed here at ±6/+24 hours. **Sensitivity is reported over
  {±3/+12, ±6/+24, ±12/+48}** and the primary result must survive all three.
- Storm times are converted to UTC under the **local-standard-time** reading.
  The daylight reading is the sensitivity check; the primary result must survive
  both, and the 65.6% of events affected makes this non-optional.
- Severity is taken from **reanalysis wind gust and ice accretion**, not from
  Storm Events `MAGNITUDE`, which is populated on under half of events and is a
  report rather than a measurement.
- County-events matching more than one episode are assigned to the episode whose
  window centre is nearest the peak tick, and the multiply-matched count is
  reported.

## 5. Models

**Primary — stratified Cox proportional hazards.**
Time-to-restoration from peak, stratified by storm episode (so the baseline
hazard is estimated within storm and never across storms), with a shared frailty
term by utility. Covariates: income quartile (the estimand), log population,
rural-urban continuum code, non-IOU share of utilities, peak fraction of
customers out, and reanalysis severity. Inverse-probability weights from the M0
coverage model.

Proportional hazards is **tested, not assumed**, via Schoenfeld residuals. If it
fails for the income term, the primary switches to an **accelerated failure time
model** with a log-logistic baseline, and that switch is reported as a deviation.

**Secondary — competing risks.** Restoration versus rolling into a second storm
episode, via Fine–Gray subdistribution hazards.

**Falsification, all pre-specified:**

- **Placebo window:** the same model on the 14 days *preceding* each episode.
  A significant income effect there indicates confounding, not restoration.
- **Negative control outcome:** blue-sky events (no episode within the window).
  Income should not predict their duration through storm response.
- **Negative control exposure:** substituting a covariate with no mechanism —
  county land area — for income.
- **Unobserved confounding:** E-value for the primary hazard ratio.

## 6. Decision thresholds

Fixed before any estimate exists.

| Outcome | Threshold |
|---|---|
| **Positive** | Hazard ratio for lowest vs highest income quartile ≤ **0.90** (i.e. ≥10% slower restoration), 95% CI excluding 1.0, surviving all 27 segmentation sets, all 3 join windows and both DST readings |
| **Null** | CI includes 1.0, **and** the design has power ≥0.80 to detect HR 0.90 at the realised sample size |
| **Underpowered** | CI includes 1.0 and power < 0.80 — reported as underpowered, never as null |
| **Unanswerable** | Manski-style worst-case bounds on the HR span 1.0 after coverage weighting |

Power is computed from the realised number of events and episodes **before** the
model is fitted, and recorded.

**A null result is published with the same prominence as a positive one.** So is
"unanswerable".

## 7. What would make this fail

- **The bounds are too wide.** If coverage weighting and worst-case bounds
  cannot separate income quartiles, the answer is *"public data cannot answer
  this question, and here is the proof."*
- **The segmentation drives the result.** If the sign flips across the 27
  parameter sets, there is no finding.
- **The join window drives the result.** If it moves across the three windows,
  the join is measuring coincidence.
- **The DST reading drives the result.** A one-hour clock ambiguity should not
  change a multi-hour restoration difference. If it does, the join is too tight.
- **The IOU restriction eats the question.** If, after conditioning on
  ownership, the observed sample has too little income variation within storm
  episodes, the comparison cannot be made and the project says so.
- **Proportional hazards fails and the AFT disagrees with the Cox.** Two models
  disagreeing about the sign is a finding about the data, not about restoration.

## 8. Reporting commitments

- Backtest and any live-forward results reported in separate columns, never
  pooled.
- Every exclusion counted, with its population.
- The 27-set sweep table published beside the headline, not in an appendix.
- The generalisation limit — investor-owned, more urban America — stated in the
  headline, not the methods.
- The major-event-day result (§0) reported separately and never merged with the
  restoration estimate; one is arithmetic on filings, the other is a model.

---

*Amendments below this line, numbered, dated, with reasons.*

---

## Amendment 1 — 2026-09-02 — the monitoring rule was not measurable

**What §2 said:** admit "only county-events whose county is observed in EAGLE-I
for the entire calendar month containing the event."

**Why it fails.** EAGLE-I writes a row only when somebody is out. A county with
power all month produces no rows, and is byte-for-byte identical to a county
nobody watched all month. "Observed for the entire month" is not a property
this data can express, and registering it was a mistake. It is recorded here
rather than quietly reinterpreted, because reinterpreting a registered rule
after seeing the data is the failure this document exists to prevent.

**What replaces it,** both measurable, both applied:

1. **Bracketing.** The county produced observations in the month *before* and
   the month *after* the event's month (waived at the panel's first and last
   month). Monitoring that brackets an event is the best available evidence it
   was continuous through it. This is usable because blank months are rare
   where coverage is good: among the 1,611 counties present in ≥130 of the 134
   panel months, the mean number of blank months is **0.38**.

2. **Corroboration.** The county reappears in the record within **30 days**
   after the event ends. This targets the specific failure that would bias the
   outcome — a county that stops being scraped mid-outage yields an event that
   looks restored when it was only abandoned. Collector-wide gaps are already
   flagged as censoring; this catches the county-specific version, which
   nothing else would. Right-censored events are exempt, since their ending is
   already declared unobserved.

**Effect on the sample,** measured after the rule was fixed and before any
covariate was attached: bracketing removes 4,197 events, corroboration removes
a further 488. Together **0.38%** of the post-exclusion sample.

**What did not change:** the estimand, the primary parameter set, the outcome,
the models, the thresholds, or the failure conditions.

---

## Amendment 2 — 2026-09-02 — the outcome has a floor at the grid resolution

**Not a change of rule; a disclosure required before M3.**

`restore_hours_from_peak` is zero for **8.16%** of eligible events and ≤15
minutes for **22.17%**, because the peak and the last tick above the floor fall
in the same or adjacent 15-minute stamps. These are not zero-duration events.
They are events whose duration is **below the measurement resolution**, and
they must enter the model as interval-censored in (0, 15] minutes — which §3
already commits to, but which had not been quantified when §3 was written.

The mass at the floor falls to 5.51% once events are restricted to those
peaking above 5% of county customers, and the tail beyond three days grows from
0.26% to 1.42%, so the floor is populated mostly by small blue-sky events that
the storm join in §4 is expected to remove. **That expectation is stated here
in advance and will be reported as met or not met**, rather than assumed.

*Outcome: met. After the join the floor falls to 7.86% and median restoration
rises from 1.0 h to 1.5 h, p90 from 5.0 h to 11.25 h.*

---

## Amendment 3 — 2026-09-03 — ERA5 detects storms but cannot rank them

§4 specified severity from "reanalysis wind gust and ice accretion", on the
grounds that Storm Events `MAGNITUDE` is populated on under half of events and
is a report rather than a measurement. That reasoning stands. It was not a
licence to use ERA5 unchecked, and checking it changed the specification.

**What was measured.** ERA5 daily maximum 10 m gust, area-weighted onto
counties, against Storm Events reported gusts for the same county-day.
Measured reports (`MG`) and estimated reports (`EG`) are never pooled: 176,658
of the land wind reports are somebody's estimate and only ~69,000 are
anemometer readings, and validating a physical model against an eyeball tests
the eyeball. January, February and June 2020; 280,530 county-days.

**Finding 1 — ERA5 cannot rank intensity among reported storms.** Against
measured gusts, n = 2,561: Pearson r = −0.054, Spearman ρ = −0.050. Binned by
reported intensity the relationship is not merely flat, it is inverted:

| Reported | n | ERA5 mean | Ratio |
|---|---:|---:|---:|
| <40 kt | 130 | 20.0 m/s | 1.03 |
| 50–60 kt | 1,467 | 18.2 | 0.65 |
| 70 kt+ | 175 | **17.5** | **0.41** |

Reported intensity rises 122% across those bands; ERA5 falls 13%. The
prior hypothesis — that ERA5 would handle synoptic High Wind well and
convective Thunderstorm Wind badly — was **wrong in this test**: High Wind is
the worse of the two (r = −0.151 against +0.157).

The physical reading is that reported magnitude is a *point* extreme, and the
more extreme it is the smaller the structure producing it, so a 28 km cell
averages away more of exactly the events that report highest. Using ERA5 as a
continuous intensity control would therefore control *hardest* for the mildest
events and *least* for the most damaging.

**Finding 2 — ERA5 detects storm days extremely well, and best where it
matters most.** Against every county-day, storm and calm alike:

| Period | County-days | Storm mean | Calm mean | AUC | Cohen's d |
|---|---:|---:|---:|---:|---:|
| January 2020 | 96,627 | 21.25 m/s | 10.97 | **0.949** | **2.43** |
| February 2020 | 90,393 | 20.29 | 11.36 | **0.926** | 2.14 |
| June 2020 | 93,510 | 14.22 | 10.86 | 0.686 | 0.74 |
| All three | 280,530 | 17.09 | 11.06 | 0.788 | 1.21 |

A 28 km cell resolves a 500 km winter system and cannot resolve a 5 km
thunderstorm outflow, and the numbers say exactly that. The seasons where ERA5
is strongest are the ice and wind events that produce multi-day restorations —
the outcomes this project is about.

**What changes in the specification:**

1. Severity enters the model as an **ordinal band of the county-relative
   percentile** of daily maximum gust, not as a continuous m/s value. A 15 m/s
   gust is routine in Wyoming and remarkable in Alabama; the percentile form
   retains almost all the discrimination (AUC 0.778 against 0.788) while
   removing that confound.
2. Severity is **interacted with storm class** (convective vs synoptic, from
   the Storm Events event type). The measurement quality differs by a factor of
   three in effect size between them, and treating them as one variable applies
   summer's poor measurement to winter's good one.
3. **Measured `MG` magnitude is added as a complementary control** where
   available. It is near-orthogonal to ERA5, so it carries the point-extreme
   information ERA5 structurally cannot.
4. **No claim will be made that severity is fully controlled for convective
   events.** The residual confounding is stated as a limitation in the
   headline, and a sensitivity analysis restricted to synoptic-season events
   (November–March), where AUC is 0.93–0.95, is added as a robustness check.

**What does not change:** the estimand, the sample, the primary parameter set,
the storm-join windows, the outcome, or the decision thresholds. The primary
design already carries **storm-episode fixed effects**, so counties are
compared within the same storm and much of the between-storm severity variation
is absorbed regardless.

**Caveat on the caveat:** this is three months of one year. The full-panel
fetch will re-run this validation across all twelve years and all seasons
before M3 fits anything, and if the seasonal pattern does not replicate, this
amendment is revised again.

---

## Amendment 4 — 2026-09-03 — the intervals are too narrow, and the fix is a cluster bootstrap

**An amendment was pre-authorised on a different premise, and that premise
failed.** At 40 replications the stratified Cox appeared to exaggerate the
hazard ratio by 3.00%, which — since section 6 declares a positive at
HR ≤ 0.90 — would have justified tightening the rule to require the *interval*
below the threshold rather than the point estimate.

At 200 replications that bias is **−1.00%, 1.42 SE from zero**. It was Monte
Carlo noise. Tightening the threshold on it would have made the study
needlessly conservative to protect against something that is not there, so the
originally authorised amendment is **not made**.

Two results are now settled instead, and one of them requires action.

**Settled, no action needed.** The 15-minute grid does not bias the estimate:
exact times −1.77%, gridded −1.00%, with the gridded estimator *closer* to
truth. Amendment 2 is discharged. And stratification is load-bearing: dropping
it returns −45.03% at 200 replications against −45.57% at 40, replicating to
within half a percentage point, while carrying the smallest standard deviation
of any estimator.

**Not settled, and now unambiguous: the confidence intervals under-cover.**

| | Coverage | Nominal | Distance |
|---|---:|---:|---:|
| Exact times | 90.0% | 95% | 3.24 SE below |
| **15-minute grid** | **91.5%** | 95% | **2.27 SE below** |

At 40 replications this was within a standard error and was left alone. At 200
it is not. A 91.5% interval reported as 95% means the true false-positive rate
is roughly **8.5%, not 5%** — the same inflated Type I error the abandoned
amendment was meant to guard against, located in the standard errors rather
than the point estimate, and biting hardest on exactly the positive finding
this project would most want to claim.

The cause is the utility frailty: it is present in the data-generating process
and not in the model. Cluster-robust standard errors compensate partly and not
fully.

### What changes

**The confidence interval for the primary estimate is derived from a cluster
bootstrap over utilities**, not from the model's asymptotic or cluster-robust
variance. Utilities are resampled with replacement, every row belonging to a
sampled utility is taken, the stratified Cox is refitted on each resample, and
the interval is the 2.5th and 97.5th percentiles of the bootstrap distribution
of the log hazard ratio.

Utilities are the resampling unit because they are the level at which the
unmodelled dependence lives. Episodes remain strata within each resample, and
episodes that lose exposure variation in a resample are dropped there, exactly
as in the primary fit.

**This is a gate, not an improvement.** The bootstrap must reach **≥94%
coverage of a planted hazard ratio on the synthetic harness** before it is
applied to any real restoration time. If it does not, the interval is still
wrong and the correct response is to say so rather than to ship a nicer number.

### What does not change

The estimand, the sample, the primary parameter set, the storm-join windows,
the outcome, the models, or the decision thresholds. Section 6 still declares a
positive at HR ≤ 0.90 with a 95% interval excluding 1.0 — the interval is
simply computed by a method that has been shown to cover.

### Recorded honestly

The point estimate needed no correction. The interval did. Reporting one and
not the other, or quietly widening the interval by a fudge factor rather than
fixing the variance estimator, would both have been easier and neither would
have been defensible.

---

## Amendment 5 — 2026-09-13 — the negative control found confounding, which is not the same as finding nothing

**Section 6 anticipated a clean falsification and did not get one.** The
registered expectation was that income would separate the storm rows and *not*
the blue-sky ones. Unlocked after the primary model, the income-stratified
cells separate in both — and more steeply in the control.

| Median restoration | Q1 <$52k | Q2 | Q3 | Q4 >$71k | Q1/Q4 |
|---|---:|---:|---:|---:|---:|
| Storm-linked | 1.50 h | 1.50 h | 1.50 h | 1.25 h | **1.20×** |
| Blue-sky | 1.25 h | 1.00 h | 1.00 h | 0.75 h | **1.67×** |

Read literally against the sentence in section 6, that is the failure
condition. It is not, and the reason matters more than the result.

### What those cells are, and what they cannot do

They are **unadjusted marginal medians**. They hold nothing fixed: not the
storm, not measured severity, not ownership, not population, not rurality. The
registered estimand is none of those things — it is a *within-episode*
comparison with all of them held fixed, which is why it exists.

Blue-sky outages are equipment failures, animals, vehicles and planned work on
calm days. A gradient there cannot be storm-response inequity, because there is
no storm response involved. What it can be, and what the covariate profile of
these counties says it is, is structural: poorer counties are more rural, with
longer circuits, older plant and thinner crew coverage, and that shows up in
every outage they have. The same gradient appears in the storm rows for the
same reason, and the unadjusted storm figure cannot tell the two apart.

So the control did exactly what a control is for. It demonstrated that the
comparison almost anyone would run first — median duration by income quartile —
returns an income effect that **adjustment does not support**: the registered
estimand returns HR 0.96 with a bootstrap interval of [0.8831, 1.0400], at
power 1.00 to detect HR 0.90 and a minimum detectable HR of 0.9731.

Finding confounding is not the same as finding nothing, and it is not a design
failure. It is the finding.

### Where this amendment must not be allowed to go

An amendment that reinterprets an inconvenient control result is exactly the
move this document exists to prevent, so the reinterpretation is bounded here
rather than left to judgement later.

**The raw cells falsify nothing in either direction.** They were never capable
of it. They are published because they are the honest starting point a reader
would otherwise compute themselves, and because the gap between them and the
adjusted estimate is the argument.

**The registered falsification test was therefore never run.** Section 6's
sentence describes an *association*, and the only version of it that can bear
weight is the adjusted one: the primary model, unchanged in every respect,
fitted to the blue-sky population.

### What changes

The negative control is restated as a model, not a table.

**The test:** fit the registered stratified Cox — same covariates, same
stratification, same cluster bootstrap over utilities — to the blue-sky
population, and compare its income coefficient to the storm one.

**The decision rule, fixed now:**

| Outcome | Reading |
|---|---|
| Blue-sky interval includes 1.0 | Control passes. The storm null stands on its own terms. |
| Blue-sky interval excludes 1.0, **same direction** as storm | **Design failure.** The model is picking up something common to both populations that is not storm response, and the storm estimate cannot be attributed to restoration behaviour. Reported as such, with the same prominence as any other result. |
| Blue-sky interval excludes 1.0, opposite direction | Reported and not explained away. It would mean the specification behaves differently on the two populations and neither estimate is trustworthy without knowing why. |

This test has not been run. Until it has, the M3 verdict stays what
`analysis/m3_results.json` already calls it: provisional, alongside the
robustness conditions section 6 imposes across the 27 segmentation sets, the
three join windows and both clock readings.

### What does not change

The estimand, the exclusions, the model, the decision thresholds and the
verdict are untouched. Amendment 5 adds a test and states its rule in advance;
it revises no number and lowers no bar.

---

## Amendment 6 — 2026-09-14 — the robustness condition, and the software that could not evaluate it

**Section 6 admits a verdict only if it survives "all 27 segmentation sets, all
3 join windows and both DST readings".** That condition was written assuming the
model would fit on each of them. On this software it does not, and the
condition as written cannot be evaluated. This records what was found, what was
done instead, and — the part that matters — why the substitute is not a lowered
bar.

### The infrastructure did not exist

Both sweeps existed as *descriptions* and threw their variants away.
`events.py` swept 27 parameter sets into `sweep_events` and dropped it;
`storm_join.py` matched every window and clock into `tmp_match` and overwrote
it. Nothing downstream could ever be fitted to them. `analysis/robustness.py`
now rebuilds each variant end to end — segmentation, eligibility, peaks, join,
severity attach — and refits.

### lifelines cannot fit 23 of the 33

Every failure carries the same matrix-inversion error, and its message —
"Suspicion is high collinearity" — is wrong. The design matrix is **full rank,
8 of 8**, with correlation no worse than samples that fit: 0.7312 against
0.7310. Nor is it sample size. `primary_6_24__dst` fails on 43,795 rows while
`primary_6_24__std` fits on 43,862, a difference of 67.

What these samples have is ties, by construction: **43,795 rows over 653
distinct durations**, which is the 15-minute grid disclosed in Amendment 2
arriving somewhere new. lifelines' Newton iteration will not invert on them.

Remedies tried, all failing: reduced Newton steps at 0.5, 0.25 and 0.1 through
`fit_options`; dropping the cluster-robust sandwich; dropping clustering
entirely; warm-starting from the converged `std` solution; and both settings of
`batch_mode`, which selects between two mathematically identical
implementations of the partial likelihood and is the one that should have
mattered given the ties.

Remedies **not** tried, deliberately: a ridge penalizer, dropping a covariate,
loosening the convergence tolerance. Each produces a number by changing what is
estimated. A robustness row that resembles the others but came from a different
estimator is worse than a missing row.

### statsmodels fits all 33

`statsmodels.duration.hazard_regression.PHReg` fits the same stratified partial
likelihood with Efron ties and converges on every variant in about 50 seconds.
The barrier was the implementation, not the data.

It is used for the **whole** table rather than only where lifelines failed. A
sensitivity table whose rows come from two estimators has rows that cannot be
compared with each other, which is the single property such a table must have.

Two differences from the registered fit, both forced:

- **Unweighted.** PHReg takes no case weights, so the coverage IPW is absent.
  Row *selection* is unchanged — `analytic_sample(weighted=True)` — so these are
  the same rows the registered model uses, differently weighted.
- **Model-based intervals.** A cluster-robust sandwich returns an all-NaN
  covariance on these samples. Amendment 4 established that model-based
  intervals here under-cover at roughly 91.5% against a nominal 95%.

### What the 33 variants show

| | |
|---|---:|
| Fitted | **33 of 33** |
| Hazard ratio range | **0.9128 to 0.9803** |
| Median | 0.9623 |
| Variants reaching the positive threshold of 0.90 | **none** |

Three checks agree. The primary specification appears in both families, reached
by different code paths, and returns 0.9636 and 0.9637. Against the registered
weighted fit of 0.96, **dropping the IPW costs 0.004**. And every variant that
lifelines could not fit now has a number; none of them was hiding anything.

### The estimate moves with outage size, and it is not noise

The ordering is systematic. The strictest event definitions sit at the bottom
and the most permissive at the top:

| Segmentation | HR | n |
|---|---:|---:|
| `gap4_cust100_frac0.02` — large outages only | **0.9128** | 16,707 |
| `gap2_cust25_frac0.005` — registered | 0.9636 | 43,862 |
| `gap4_cust10_frac0.0` — everything admitted | **0.9803** | 127,515 |

The apparent income gradient is **stronger among larger outages and washes out
as small ones are admitted**. That is consistent with the mechanism this project
is about: a fuse or a single-transformer failure is restored by whoever is
nearest, while a large multi-county event is restored by a crew-allocation
decision, and allocation is where a disparity could live. It is also consistent
with small outages being dominated by noise that dilutes any real signal.

This is a finding, not a threat to the null. Even the most favourable
segmentation — the one most likely to produce a positive — returns 0.9128 and
does not reach the 0.90 threshold section 6 requires.

### Whether this is a bar being lowered

It has to be asked, because Amendment 5 exists to stop exactly this move, and
an amendment written after discovering a condition cannot be met is the textbook
case.

The substitute is not more favourable to the null. It is **less** favourable, in
two ways that both cut against the result being reported:

1. **The intervals are too narrow.** Under-covering at 91.5% makes a false
   positive *more* likely, not less. Several variants have intervals excluding
   1.0 for exactly this reason. The substitute errs in the direction that would
   have overturned the null, and the point estimates still do not reach 0.90.
2. **The grid includes specifications chosen to be unfavourable.** The
   large-outage-only variants are where a disparity should be easiest to find,
   and the most extreme of them stops at 0.9128.

So the substitute could have produced a positive more easily than the registered
specification, and did not.

### What changes

**Section 6's robustness clause is recorded as satisfied in substance and not in
letter, and the distinction is permanent.** The verdict stays **NULL**. It rests
on `analysis/m3_results.json` alone: the registered stratified Cox, IPW-weighted,
HR 0.96 with a 1000-resample cluster bootstrap interval of [0.8831, 1.0400],
at power 1.00 to detect HR 0.90.

**No row in `analysis/robustness_results.json` carries a verdict**, including
the rows whose intervals exclude 1.0. They are the interval Amendment 4
rejected, computed on an estimator the registration does not name.

**What would settle it properly** is an implementation that takes case weights
and fits this tie structure — R's `survival::coxph` is the obvious candidate.
That is not installed here and adding it is outside this project's zero-budget
constraint. The condition is therefore open, not closed, and is recorded as
open rather than quietly marked done.

### What does not change

The estimand, the exclusions, the registered model, the decision thresholds and
the verdict are untouched. Amendment 6 records a software limitation, the
substitute used to work around it, and the limits of what that substitute
licenses. It revises no number.

---

## Amendment 7 — 2026-09-30 — the blue-sky control needs a stratum it does not have

**Written before any model has been fitted to the blue-sky population.** No
blue-sky hazard ratio, point or interval, existed when this was committed; the
commit timestamp is the evidence.

Amendment 5 registered the negative control as "the registered stratified Cox —
same covariates, same stratification, same cluster bootstrap over utilities —
fitted to the blue-sky population". The stratification cannot be the same. The
primary stratifies on **storm episode**, and a blue-sky outage is defined by
having no storm episode. As written, the test has no strata and cannot run.

### The substitute stratum, fixed now

**State × calendar day of the outage peak.** A storm episode is a group of
counties hit at the same time, in the same region, under the same weather and
the same regional utility operations. On a calm day the nearest thing is the
counties of one state on one date: same date, same weather regime, largely the
same utilities and regulator. It is coarser than an episode and that is
disclosed rather than argued away.

Alternatives considered and rejected before seeing any result: *utility ×
month* (strata too long — a month is not an event), *county* (removes the
income contrast entirely, since income does not vary within a county), *no
strata* (Amendment 5's own simulation shows that returns a confident, 45%-wrong
answer).

### Everything else is the registered specification

- Population: eligible events with no storm episode in the registered
  −6h/+24h window, 2015–2025, Q1 against Q4 on the same national quartiles.
- Covariates: the registered set. Severity is the same county-relative ERA5
  gust band on the peak day. `is_convective` and its interaction are zero by
  definition on calm days and are dropped as constants, not as a choice.
- Weights: the same trimmed coverage IPW.
- Power computed on the analytic sample **before** fitting, and recorded.
- Interval: the same 1,000-resample cluster bootstrap over utilities, same
  seed, same estimator (`fastcox`). Resamples are drawn in the same order and
  fitted in parallel; parallelism changes wall-clock time, not any draw.
- If lifelines cannot fit the point estimate (Amendment 6's tie failure), the
  point estimate is the median of the bootstrap draws and that is reported.

### A bridge, reported and not decisive

The storm population is refitted with the **same substitute stratum** (state ×
day) as a point estimate. If the storm estimate moves materially under the
coarser stratum, the blue-sky comparison is read with that in mind. It decides
nothing.

### The decision rule is Amendment 5's, unchanged

| Blue-sky bootstrap interval | Reading |
|---|---|
| Includes 1.0 | Control passes. The storm null stands on its own terms. |
| Excludes 1.0, same direction as storm (HR < 1) | **Design failure**, reported with the same prominence as the verdict. |
| Excludes 1.0, opposite direction | Reported and not explained away. |

Until this runs, the M3 verdict is **provisional**, as Amendment 5 says.

### Result — 2026-09-30, appended after the run

Recorded here so the amendment and its outcome sit together; nothing above
was edited.

| | |
|---|---|
| Analytic sample | 277,169 calm-day outages, 37,493 state-days, power 1.00 for HR 0.90 |
| Point estimate (lifelines, IPW, cluster-robust) | HR 0.9469 |
| **Bootstrap interval, 1,000 resamples, 0 failures** | **[0.8984, 1.0113]** |
| Bridge: storm population on state × day | HR 0.8942 (not decisive) |

**Reading, per the rule above: the interval includes 1.0. The control passes
and the storm NULL stands.** The margin is about one percent, and the bridge
shows the substitute stratum is looser than a storm episode, so the pass is
reported as narrow. `analysis/negative_control_model_results.json`.

---

## Amendment 8 — 2026-09-30 — the robustness clause, with the registered estimator

**Written before any weighted variant has been fitted.** Amendment 6 left
section 6's robustness clause open because no available implementation took
case weights and fitted this tie structure. This amendment closes that gap
with code rather than a new dependency, and fixes how the result is read
before it exists.

### The estimator

`analysis/fastcox.py`, already validated against lifelines and used for the
registered bootstrap, is extended with **case weights** (the weighted Efron
likelihood, as in R's `survival::coxph`) and a **cluster-robust sandwich over
utilities** (Lin–Wei, Efron score residuals).

**Gate, before any variant is read:** on the registered primary sample it must
reproduce the registered lifelines fit — HR 0.96 and its cluster-robust
interval [0.9038, 1.0197] — to within 0.002 on each figure. If it does not,
nothing below runs and the failure is recorded.

### What is fitted

All 33 variants from Amendment 6 — same rows, same covariates, now **IPW-weighted
and cluster-robust**, which is the registered specification. The statsmodels
table is kept beside it, not overwritten.

### How it is read — fixed now

1. **Positive rule (section 6).** Any variant with weighted HR ≤ 0.90 and an
   interval excluding 1.0 would contradict the NULL. For any variant whose
   point estimate is ≤ 0.90, the interval that decides is the registered one:
   the 1,000-resample cluster bootstrap (Amendment 4), fitted for that variant.
2. **Sign (section 7).** If the sign of log HR flips across variants, that is
   reported as the segmentation or join driving the result.
3. **Sandwich intervals are descriptive.** Amendment 4 showed they under-cover;
   a variant whose sandwich interval excludes 1.0 is counted and reported, and
   gets the bootstrap before any reading is attached to it.

**The clause is satisfied in letter** if no variant meets the positive rule
under its registered interval and the sign does not flip. Otherwise the NULL
is reported as not robust, with the variants that broke it named.

---

## Amendment 9 — 2026-09-30 — the gate passed on the estimate and failed on the interval

**Written after the Amendment 8 gate ran and before any variant was fitted.**

| On the registered primary sample | Point | Cluster-robust interval |
|---|---:|---|
| Registered lifelines fit | 0.9600 | [0.9038, 1.0197] |
| Weighted `fastcox` | **0.9600** | [0.9096, 1.0132] |

The point estimate reproduces exactly; the coefficients agree to ~1e-8 on
synthetic data as well. **The interval misses the 0.002 gate by 0.006.**

The cause was isolated before anything else ran. On synthetic data with
continuous times the two sandwiches agree to every printed digit; with times
on a grid they differ by 1–3%. The difference is how score residuals treat
tied events: `fastcox` uses Efron residuals (R's `coxscore`), lifelines does
not. On this outcome, where ties are the norm, that is enough to move the
interval.

**What follows, fixed now:**

- The gate is recorded as **failed on the interval**. `fastcox` sandwich
  intervals are **not used** anywhere in the robustness table — not as
  evidence, not as description.
- The gate **passed on the point estimate**, which is what Amendment 8's
  reading turns on: a variant can only meet the positive rule if its weighted
  HR is ≤ 0.90, and any such variant is decided by its own 1,000-resample
  cluster bootstrap, as Amendment 8 already required.
- Sign (section 7) is read from the weighted point estimates.

So the clause is decided by the validated point estimates and, where needed,
the registered bootstrap. The unvalidated interval plays no part.

---

## Amendment 10 — 2026-10-01 — a storm's type was chosen at random on ties

**Written after the weighted robustness table and before anything is refitted.**

Amendment 8's table flagged one variant, `join/tight_3_12__dst`, at HR 0.8973.
Rebuilt from scratch — alone, and again in the table's own order — the same
variant, same 40,156 rows, returns **0.9647** with the score at 1e-11. The
0.8973 does not reproduce.

The cause: a storm episode's type is its most frequent NOAA event type, taken
with `mode()`. When two types tie, DuckDB picks either, differently between
runs. Three identical queries disagreed on 20–46 of 118,189 episodes. Of 6,037
tied episodes, 1,294 tie across classes (convective against synoptic), which
flips `is_convective` and `sev_x_convective` for **up to 1,643 of 263,118
matched events** from one run to the next. This was in the pipeline from M2
onward, including the registered M3 fit.

### What changes

- **Ties are broken deterministically: most frequent, then alphabetical.**
  Both places that take the mode (`storm_join.py`, `attach_severity.py`).
  Alphabetical is chosen because it carries no information about the outcome.
- `matched_with_severity` is rebuilt, and the **registered primary point
  estimate is refitted** on it. If it moves from 0.96 at two decimals, that is
  reported and the registered bootstrap is rerun; if not, the registered
  interval stands and the refit is recorded beside it.
- The weighted robustness table (Amendment 8) is **rerun in full** under the
  fix, with the score at the returned coefficients recorded for every row, so a
  stalled fit cannot pass as a result. The 0.8973 row is superseded, not
  deleted: the old file is kept.
- Amendment 8's reading is then applied, unchanged, to the new table.

---

## Amendment 11 — 2026-10-01 — a covariate the strata absorb, and the real cause of the 0.8973

**Written after the rerun under Amendment 10 and before the fix is applied.**

The rerun left four of 33 variants unconverged, two of which had converged
before. Tracing Newton on one of them: the log-likelihood converges in six
steps, and the Hessian's largest eigenvalue is ~1e-13 — **one direction is
exactly flat**. On the registered primary sample:

| Covariate | Strata in which it varies |
|---|---:|
| `is_convective` | **0 of 4,232** |
| every other covariate | 1,624 to 4,232 |

A storm's class is a property of the storm, so it is constant within every
stratum and the stratification absorbs it entirely. Its coefficient is not
identified. The income coefficient is unaffected in exact arithmetic, but
Newton on a singular Hessian can step far along the flat direction, where the
linear predictor clips and the fit stalls somewhere wrong.

**This, not the tie-break, is the most likely cause of the 0.8973 row.** The
Amendment 10 tie-break was a real defect and stays fixed, but it moves 0.6% of
rows; a stalled fit explains a 0.06 shift and the non-reproduction. Amendment
10's attribution is withdrawn here rather than edited there.

It is also the likely cause of Amendment 6's finding that lifelines "cannot fit
23 of 33": the collinearity message it gave, judged wrong there because the
design matrix is full rank, was right about the thing that matters — the design
is rank-deficient **within strata**, which is where a stratified Cox lives.

### What changes

- `fastcox` drops any column with no within-stratum variation before fitting
  and reports its coefficient as 0 (absorbed into the baseline). This changes
  no identified quantity; it removes a direction the likelihood cannot see.
- Registered primary refitted as a check: its HR must stay 0.9600.
- The four unconverged variants are refitted; the 29 converged rows stand,
  since their score was already ~0 and the income coefficient does not depend
  on the flat direction.
- `sev_x_convective` varies within strata (1,624 of 4,232) and stays.

### Result — the robustness clause, 2026-10-01

All 33 variants refitted fresh under Amendments 10 and 11, with the registered
weighted specification. `analysis/robustness_weighted_results.json`.

| | |
|---|---:|
| Fitted and converged | **33 of 33** (largest score at the returned coefficients 4.4e-6) |
| Hazard ratio range | **0.9118 to 0.9844**, median 0.9604 |
| Variants at or below 0.90 | **none** — no bootstrap required |
| Sign flips | none |
| Registered primary, refitted | 0.9600, unchanged |

**Section 6's robustness clause is satisfied in letter, under the registered
specification.** No variant can meet the positive rule, since none reaches
HR 0.90. Amendment 6's "satisfied in substance, not in letter" is superseded.
The NULL stands.
