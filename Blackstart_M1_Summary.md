# Blackstart — M1 Summary

**The unit of analysis has been constructed, and the sweep says the project's
central quantity is not an artifact of how it was constructed.**

Run 2026-09-02 · 249,316,543 observations · every figure reproducible from
`analysis/events.py` and `analysis/eligibility.py`.

---

## 1. There are no outages in this data, so they had to be built

EAGLE-I is a sparse counter, not a list of events: one row per county per
15-minute tick, existing only while somebody was out. "An outage began here,
peaked here, and was restored here" is not in the file.

Segmentation cuts each county's series into runs, with three decisions that
would each be wrong if made naively:

- **Runs are measured in live ticks, not wall-clock time.** There are 1,947
  stamps where no county in America reported. Splitting a county's run at those
  would manufacture two short outages out of one long one — and would do it
  preferentially during large events, which is exactly when the collector is
  most likely to fall over. Using the national tick calendar removes that.
- **An event touching a collection gap is censored, not short.** Its end was
  never observed. It is flagged rather than averaged in at a duration nobody
  saw.
- **Every duration is interval-censored at 15 minutes**, because the grid is.

At the registered parameters: **1,267,451 events across 3,042 counties**,
2014–2025.

## 2. The sample, after the registered exclusions

| Step | Events | Removed |
|---|---:|---:|
| All constructed events | 1,267,451 | |
| In period (2015 onward) | 1,259,297 | 8,154 |
| Not a territory | 1,245,829 | 13,468 |
| Not in the Connecticut overlap | 1,245,811 | 18 |
| Monitoring brackets the event | 1,241,614 | 4,197 |
| Restoration corroborated (or censored) | **1,241,126** | 488 |

**1,241,126 eligible events across 3,020 counties.**

| | |
|---|---|
| Median restoration from peak | **1.0 h** |
| p90 | 5.0 h |
| p99 | 29.5 h |
| Right-censored | 2,931 (0.236%) |
| Left-truncated | 3,171 |

## 3. The sweep: which conclusions survive the analyst

27 parameter sets — gap tolerance (1, 2, 4 ticks) × absolute floor (10, 25, 100
customers) × relative floor (0%, 0.5%, 2% of county customers).

| | Min | Max | Ratio |
|---|---:|---:|---:|
| **Events counted** | 469,400 | 5,689,892 | **12.12×** |
| Median span | 1.75 h | 2.25 h | 1.29× |
| **Median restoration from peak** | **1.00 h** | **1.25 h** | **1.25×** |
| p90 restoration | 4.75 h | 6.00 h | 1.26× |
| Censoring rate | 0.46% | 0.50% | 1.09× |

Every one of the 27 sets returns a median restoration of either 1.00 or 1.25
hours. A **twelve-fold** swing in how many outages you believe exist moves the
typical duration by **25%**, and moves the censoring rate not at all.

**This is the most important thing M1 produced.** Blackstart's outcome is a
duration. A project asking "which counties have more outages" would be
unsalvageable on this data — the answer would be whatever its author chose. A
project asking "where does restoration take longer" is asking something the
data can actually support.

The pre-registration requires the eventual headline to hold across all 27 sets,
not merely at the primary one.

## 4. Two amendments, both because the registration was wrong

Full text in [`PREREGISTRATION.md`](PREREGISTRATION.md).

**Amendment 1 — the monitoring rule was not measurable.** The registration
admitted events only where the county was "observed in EAGLE-I for the entire
calendar month". That cannot be evaluated: a row exists only when somebody is
out, so a county with power all month is byte-for-byte identical to a county
nobody watched. Reinterpreting it quietly after seeing the data is precisely
the failure the document exists to prevent, so it was amended on the record.

Replaced with two rules that can be evaluated:

- **Bracketing** — the county reported in the month before and the month after.
  Usable because blank months are rare where coverage is good: among the 1,611
  counties present in ≥130 of 134 panel months, the mean blank count is **0.38**.
- **Corroboration** — the county reappears within 30 days after the event ends.
  This targets the failure that would actually bias the outcome: a county that
  stops being scraped mid-outage produces an event that looks *restored* when
  it was only *abandoned*. Collector-wide gaps were already flagged; nothing
  else would have caught the county-specific version.

Combined effect: **0.38%** of the sample.

**Amendment 2 — the outcome floors at the grid resolution.** 8.16% of eligible
events restore within one 15-minute tick of their peak, and 22.17% within one
tick or less. These are not zero-duration events; they are events shorter than
the instrument can measure, and they enter M3 interval-censored in (0, 15]
minutes.

The amendment made a prediction in advance: the storm join would thin that
floor. It did — see §5.

## 5. Handover to M2: the storm join runs

Reported here because it tests an M1 prediction, not because M2 is finished.

| Window / clock | Matched | % eligible | Counties | Episodes | Median | p90 | Multi-matched |
|---|---:|---:|---:|---:|---:|---:|---:|
| **±6/+24 std (primary)** | **263,118** | **21.2%** | 2,996 | 51,538 | 1.50 h | 11.25 h | 11.7% |
| ±6/+24 dst | 262,908 | 21.2% | 2,995 | 51,549 | 1.50 h | 11.25 h | 11.6% |
| ±3/+12 std | 237,276 | 19.1% | 2,994 | 48,327 | 1.50 h | 12.25 h | 9.6% |
| ±12/+48 std | 298,860 | 24.1% | 2,997 | 55,250 | 1.25 h | 10.00 h | 15.4% |

**The daylight-saving ambiguity is dead as a threat.** It affects 65.6% of the
storm panel and was one of three binding robustness requirements. Moving every
affected event by an hour changes the matched sample by **210 events out of
263,118 — 0.08%** — and leaves the median and p90 identical to two decimal
places. That requirement is met by a margin that makes it uninteresting, which
is the best outcome a robustness check can have.

**Amendment 2's prediction: met.** The floor thins from 8.16% to 7.86%, and
more tellingly the median restoration rises from 1.0 h to 1.5 h and p90 from
5.0 h to 11.25 h. Storm-linked outages are substantively longer than the
blue-sky population, as they should be.

**Only 21.2% of eligible events match a storm episode.** The other 79% are
blue-sky outages — equipment failure, vehicles, animals, planned work. That is
not a loss; §5 of the pre-registration specifies exactly that population as the
**negative-control outcome**, where income should *not* predict duration
through storm response.

---

## What M1 did not do

No restoration time has been regressed on anything. No county has been
described as under-served. The severity covariate is not attached yet — ERA5
access is verified and the county overlay is built (3,117 counties, 30,885
cell-county pairs), but the fetch has not run, and one caveat is already known:
a probe over Iowa on 2020-08-10, the day of the Midwest derecho, returned a
peak gust of 53 km/h against measured gusts above 200 km/h. ERA5's 28 km grid
cannot resolve a derecho core. Before M2 relies on it, ERA5 gusts will be
validated against Storm Events' own `MAGNITUDE` on the ~49% of events that
report one, and any patterned disagreement goes in FINDINGS and, if it changes
the design, into a third amendment.
