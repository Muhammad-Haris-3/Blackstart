# Blackstart — M0 Summary

**The pipeline is built, the coverage gate is measured on all twelve years, and
the blueprint's partial-sample figures were wrong in one direction that
matters.**

Run 2026-09-02 · Python 3.14.7 · DuckDB 1.5.5 · every figure reproducible from
`ingest/` and `analysis/`.

**249,316,543 observations** · 3,113 counties · 2014-11-01 to 2025-12-31 ·
11.6 GB of CSV, every file md5-verified against the publisher.

---

## 1. The gate: is the silence in this archive ignorable?

**No — but not for the reason the project was built on, and not in a way that
kills it.**

The blueprint measured coverage on 2014–2017, four of the twelve years, and
labelled it as a partial sample. Recomputed on the complete archive:

| Measure | 2014–2017 sample | **Full archive** |
|---|---|---|
| Counties never observed | 264 (8.4%) | **50 (1.59%)** |
| People in them | 8,305,951 | **348,001** |
| Share of US population | 2.5% | **0.10%** |
| Timeline with no national observation | 1.15% | **0.497%** |
| Non-IOU odds ratio (ever observed) | 0.003 | 0.000 |
| Pseudo-R² | 0.289 | 0.357 |

**The partial sample overstated the missing population by a factor of 24.**
EAGLE-I's collection expanded steadily across the panel — 2,152 counties
reported in 2014, 3,076 in 2025 — so measuring coverage on the archive's
earliest years measures the programme's infancy and calls it a defect. That was
the single largest correction M0 made, and it corrected the project's own
headline downward.

The 50 counties never observed in twelve years are concentrated exactly where
the mechanism predicts: **Alaska (22) and Nebraska (14)** account for 36 of
them, with Tennessee (5) and Kansas (3) next. Nebraska is the only entirely
publicly-owned power state in the country.

## 2. "Ever observed" was the wrong question

With the full archive, only 50 counties are never observed, and a logistic
regression on an outcome that rare is close to separated — its intercept
confidence interval spans five orders of magnitude
(OR 52,108, CI [158, 17,208,870]). That is the model reporting that it cannot
locate the boundary, and it should not be read as a finding.

The better-posed question, and the one the project actually needs, is not
whether a county ever appears but **for how much of the panel it appears.** A
county that enters the record in 2019 is missing for Harvey, Irma, Maria and
Michael however completely it is observed today, so an equity comparison for a
2017 storm cannot use it.

Fitted as a fractional logit on months present out of the panel's 134 months
(n = 3,121, robust standard errors):

| Term | Odds ratio | 95% CI | p |
|---|---|---|---|
| **Non-IOU share of utilities** | **0.057** | [0.038, 0.087] | 1.5e-41 |
| log₁₀ population | 2.435 | [2.109, 2.813] | 9.0e-34 |
| Rural-urban continuum code | 0.912 | [0.886, 0.940] | 1.8e-09 |
| Median income (per $1,000) | 0.979 | [0.975, 0.983] | 2.7e-20 |

A county served entirely by cooperatives and municipals is present for a given
month at roughly **6% the odds** of an otherwise identical county served
entirely by investor-owned utilities.

## 3. The finding, in one table

Counties grouped by how much of the 134-month panel they appear in:

| Band | Counties | Population | Median income | Non-IOU share |
|---|---:|---:|---:|---:|
| Never | 44 | 330,783 | $62,950 | **1.00** |
| Under 25% of panel | 51 | 596,047 | $60,328 | **1.00** |
| 25–75% | 370 | 19,194,750 | $60,858 | 0.80 |
| 75–99% | 1,212 | 97,481,067 | $61,275 | 0.67 |
| 99–100% | 1,444 | 212,464,110 | $60,324 | 0.67 |

*(Bands cover the 3,121 counties with complete covariates; the universe is
3,144.)*

**Read the income column: $62,950, $60,328, $60,858, $61,275, $60,324. It does
not move.**

**Now read the ownership column: 1.00, 1.00, 0.80, 0.67, 0.67. It moves
monotonically, and the two worst-covered bands are served entirely by
non-investor-owned utilities.**

Coverage in this archive is graded by **who owns the wires**, and not at all by
how rich the county is. The income coefficient in the model is real
(p = 2.7e-20) and tiny — 2.1% of odds per $1,000 — and the raw bands show no
income gradient whatsoever.

**465 counties, home to 20,121,580 people, appear in under 75% of the panel.**
That is the honest size of the problem: not 50 counties and 348,000 people, and
not 264 counties and 8.3 million, but 465 counties and 20 million, present some
of the time.

## 4. What that means for the project

**The gate passes, with two conditions written into the design.**

*Passes*, because the missingness is orthogonal to the exposure the eventual
claim rests on. Income does not predict coverage in any way that could
manufacture an equity result. Had the bands shown a gradient, the honest output
of this project would have been bounds and no point estimate.

*Condition one:* every model conditions on ownership and county size, and the
coverage weight from this model carries forward into M3 and M4 as an
inverse-probability weight, not as a footnote.

*Condition two:* the population the finding generalises to is **investor-owned,
more urban America**. Saying otherwise would be a lie. The 465 partially
covered counties can enter storm-specific analyses only for storms inside their
observed window, and that window is checked per storm rather than assumed.

## 5. The mechanism still reproduces someone else's number

Unchanged by re-measurement, because it never depended on the outage data at
all. The ownership variable is built from EIA-861 — different agency, mandatory
annual filing, not a scrape — and correlated against ORNL's own published
state-level coverage for 2022:

| | n | Pearson r | Spearman ρ | p |
|---|---|---|---|---|
| Coverage vs non-IOU share | 50 states | −0.685 | **−0.785** | 1.5e-11 |
| Coverage vs cooperative share | 50 states | −0.356 | −0.514 | 1.3e-04 |

## 6. The archive is missing New Year's Eve, eight years running

Found while auditing the national tick calendar. The longest gaps in the
timeline are not storms or server failures. They are the file boundaries:

| Years | Last timestamp in the annual file |
|---|---|
| **2014–2021** | `12-31 00:00:00` |
| 2022–2025 | `12-31 23:45:00` |

For eight consecutive years the archive stops at midnight on 31 December and
resumes at midnight on 1 January, so **the whole of New Year's Eve is absent
from 2014 through 2021**. That single systematic truncation accounts for
roughly 760 of the 1,947 fifteen-minute stamps with no national observation —
about **39% of every national blind spot in the archive**.

Anyone computing an annual outage total from these files is missing a day per
year for eight years, and the missing day is a public holiday with heavy
residential load.

The other blind spots are genuine: 494 gaps in total, the longest a **24.5-hour
national outage** from 2015-01-06 22:45 to 2015-01-07 23:15.

## 7. Schema and structure checks, full archive

| Check | Result |
|---|---|
| 15-minute grid | **holds** |
| Duplicate `(fips, ts)` pairs | **0** across 249 million rows |
| FIPS codes not 5 digits | **0** |
| FIPS with more than one county name | 2 |
| Years carrying `total_customers` | 2024 only |
| Distinct 15-minute stamps | 389,621 |

Three separate header schemas were found across the twelve files, and the
Connecticut geography changes inside the 2025 file with a five-day overlap
where both geographies are live. Both are documented in
[`FINDINGS.md`](FINDINGS.md) §7 and §12.

---

## What M0 did not do

No restoration time has been computed. No county has been described as
under-served. No storm has been joined to an outage. The event segmentation in
`analysis/events.py` exists and has been swept across 27 parameter sets, but
only to establish that **median duration is stable (1.14×) where event counts
are not (12.6×)** — which is what makes a duration-based question askable at
all.

The pre-registration fixing the model, the thresholds and the failure
conditions is committed next, before any restoration time exists.
