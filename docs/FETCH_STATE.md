# ERA5 fetch — state

**gust is complete.** 2015-01-01 through 2025-12-31, no gaps.

Last run: 2026-09-05 03:37 → 2026-09-06 01:40, 22h 3m, 17 quarters fetched,
**zero failures**.

---

## Resume

One field at a time. Do **not** chain them.

```bash
cd C:\projects\Blackstart\ingest && ..\.venv\Scripts\python.exe fetch_era5_quarters.py --field temp
```

When temp reports complete, repeat with `--field precip`.

Safe to run any number of times: everything already on disk is skipped.

---

## What is banked

| Field | Quarter files | Monthly parts | Covered | Remaining |
|---|---:|---:|---:|---:|
| gust | 35 | 28 | **44 / 44 — complete** | — |
| temp | 0 | 26 | 8 / 44 | 36 &nbsp;(2017Q1 → 2025Q4) |
| precip | 0 | 0 | 0 / 44 | 44 &nbsp;(2015Q1 → 2025Q4) |

**52 of 132 quarters on disk, 80 remaining.** Files live in
`data/interim/era5_{field}_quarters/` and `data/interim/era5_{field}_parts/`.
Both are gitignored. **Do not delete them.**

### The gust panel

`data/interim/era5_gust_daily.parquet`, 167 MB, built from 63 parts:

```
rows        12,524,106
counties         3,117
days             4,018      2015-01-01 -> 2025-12-31
```

12,524,106 is exactly 3,117 × 4,018, so the panel is a complete rectangle:
**no missing county-days, no duplicates, no nulls, no gaps in the day
sequence.** 4,018 days is 11 years plus the three leap days (2016, 2020, 2024),
which is the arithmetic check that the quarters were stitched without overlap
or omission.

---

## What the last run taught us about the throttle

The previous version of this file said an idle account resets the penalty, and
that a 30-minute queue on the first request means the reset failed and you
should stop. **Both halves of that were wrong**, and acting on them would have
killed a healthy run.

After a 12h 46m idle the first request queued for **23 seconds** and the whole
quarter finished in 49. The second request queued for **81 minutes**. The rest
of the run settled at 71–101 minutes per quarter and stayed there.

So the flush is real but shallow: **it buys exactly one fast request, not a
fast session.** The steady state is what matters, and it is roughly

```
80 min queue  +  ~20 s compute  +  ~30 s download and aggregate
```

Per-quarter wall clock across the 17, in order:

```
 0.8  85  77  71  87  79  73  75  91  82  83  101  100  83  77  80  80   (minutes)
```

The mid-run climb to 101 did **not** compound — it fell back to 77–83 for the
last four. Cumulative degradation within a session is real but bounded, and it
is not a reason to stop and rest.

### The rule that replaces the old one

Waiting in the queue is **free**. The penalty grows with cumulative
*submissions*, not with elapsed wait, so killing a queued request and
resubmitting is strictly worse than doing nothing — it discards the queue
position already paid for and spends a fresh submission to rejoin the back of
the line.

Stop only for a **failure**, never for a long queue. An 80-minute wait is the
normal cost of a quarter here.

### Budget for what remains

80 quarters at ~80 minutes is roughly **4.5 days of continuous running**. That
is the real cost of the severity panel, and no scheduling trick changes it —
the throttle is account-bound, so a runner or a different hour queues
identically.

---

## What was explicitly not done

**Precip was not dropped.** Cutting it would save the largest single block (44
quarters, nothing to skip) but costs the freezing-precipitation proxy, which
Amendment 3 depends on and which matters precisely for the long winter
restorations this project is about. A permanent scientific compromise to
appease a temporary scheduling problem is a bad trade.

**GitHub Actions was not used.** The throttle is account-bound, so a runner
queues identically — it buys unattended operation, not speed. At ~80 min of
wall clock per quarter, 80 quarters is roughly 6,400 runner-minutes against a
2,000-minute free allowance on a private repo.
`.github/workflows/era5-fetch.yml` stays in the repo as an architecture
artifact and is not executed.

---

## Nothing downstream is blocked by gust any more

M0, M1, the storm join, the event table, the model code, the bootstrap
validation and the test suite are all finished. `attach_severity.py` →
`run_model.py` still wait on the **full** severity panel; gust alone does not
unlock M3, because Amendment 3's severity construction interacts wind with
storm class and uses temperature and precipitation to separate ice from wind
events.
