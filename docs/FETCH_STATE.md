# ERA5 fetch — paused state

**Paused 2026-09-04 15:46 PST, deliberately.** Nothing failed. This is a manual
backoff against Copernicus fair-share throttling.

---

## Resume

One field at a time. Do **not** chain them.

```bash
cd C:\projects\Blackstart\ingest && ..\.venv\Scripts\python.exe fetch_era5_quarters.py --field gust
```

When gust reports complete, repeat with `--field temp`, then `--field precip`.

Safe to run any number of times: everything already on disk is skipped.

### Check this on the first request

Watch the gap between `accepted` and `running` in the log:

| Gap | Meaning |
|---|---|
| **under ~1 min** | the penalty flushed — the pause worked, grind away |
| **30+ min** | it did not reset — stop and rethink rather than grinding |

That one measurement is the whole point of the pause. Last time we let the
account sit idle overnight, the first request the next morning ran in
**22 seconds**.

---

## What is banked

| Field | Quarter files | Monthly parts | Covered | Remaining |
|---|---:|---:|---:|---:|
| gust | 18 | 28 | **27 / 44** | 17 &nbsp;(2021Q4 → 2025Q4) |
| temp | 0 | 26 | 8 / 44 | 36 &nbsp;(2017Q1 → 2025Q4) |
| precip | 0 | 0 | 0 / 44 | 44 &nbsp;(2015Q1 → 2025Q4) |

**35 of 132 quarters on disk, 97 remaining.** No partial downloads, nothing
corrupt. The monthly parts predate the switch to quarterly requests and are
still used: `combine()` deduplicates months against quarters on `(fips, day)`,
and a quarter whose three months are all present is skipped rather than
refetched.

> **Corrected 2026-09-04.** This table previously read `36 / 44` for gust. The
> true figure is **27 / 44** — the combined gust panel runs 2015-01-01 to
> 2021-09-30 contiguously (2,465 days, 3,117 counties, 7,683,405 county-days),
> which is 2015Q1 through 2021Q3 and nothing after. The 35/132 total was right
> because 27 + 8 + 0 = 35, so the error hid behind a correct sum.
>
> It mattered: it made gust look 8 quarters from complete when it is **17**.
> Verify with `--combine-only`, which submits nothing to Copernicus — it
> returns before `import cdsapi`.

Files live in `data/interim/era5_{field}_quarters/` and
`data/interim/era5_{field}_parts/`. Both are gitignored. **Do not delete them** —
they are the only thing the pause preserved.

---

## Why we paused

Per-quarter wall clock, in order, from the start of the quarterly run:

```
158 → 152 → 150 →  86 →  57 →  51 →  43 →  39 →  38   (improving)
 46 →  67 →  77 →  85 →  77 →  97 → 107                (degrading)
```

The queue improved to 38 minutes through the morning, then climbed steadily to
107 minutes across seven consecutive quarters. Compute is ~2–4 minutes
throughout; everything else is waiting in line.

The pattern across two days is consistent: **the throttle tightens with
cumulative submissions and resets only after a long idle period.** Grinding
against a progressive penalty makes each subsequent request worse.

Estimates at the point of pausing: 5.2 days at the median rate, 6.3 days at the
recent rate — the fifth consecutive estimate to move the wrong way.

**Zero failures across 17 fetched quarters.** The pipeline is reliable; this is
purely rationing at the source.

---

## What was explicitly not done

**Precip was not dropped.** Cutting it would have saved the largest single
block (44 quarters, nothing to skip) but costs the freezing-precipitation
proxy, which Amendment 3 depends on and which matters precisely for the long
winter restorations this project is about. A permanent scientific compromise to
appease a temporary scheduling problem is a bad trade.

**GitHub Actions was not used.** The throttle is account-bound, so a runner
queues identically — it buys unattended operation, not speed. At ~60 min of
wall clock per quarter, 113 quarters is roughly 6,780 runner-minutes against a
2,000-minute free allowance on a private repo. `.github/workflows/era5-fetch.yml`
stays in the repo as an architecture artifact and is not executed.

---

## Nothing downstream is blocked

M0, M1, the storm join, the event table, the model code, the bootstrap
validation and the test suite are all finished. The only thing waiting on this
data is `attach_severity.py` → `run_model.py`, and both are written and proved
on synthetic data.
