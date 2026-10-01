# CLAUDE.md

Guidance for working in this repository. Everything here is something that was
learned the hard way and would otherwise be re-derived or re-broken.

## What this project is

**A utility that publishes no outage map produces no outages.** Blackstart asks
whether restoration takes longer, after the same storm, in poorer counties — and
first establishes whether the data can honestly answer that.

**Status:** M0–M3 complete. **Verdict: NULL** (HR 0.96, bootstrap [0.88, 1.04]).
Negative control (Amendments 5, 7) **passed narrowly**: HR 0.95, [0.898, 1.011].
Robustness (Amendments 8–11): 33 of 33 variants, HR 0.912–0.984.
**Not yet run (pre-registered in section 5/6):** placebo window, negative-control
exposure (land area), Manski worst-case bounds.

---

## The blinding protocol — read before touching analysis/

**The primary model and the negative control have both run.** Any new
analysis still goes in as a numbered amendment written *before* it is fitted.

- `analysis/run_model.py` refuses to run on an incomplete severity panel unless
  `--allow-partial-severity` is passed. Do not pass it casually.
- `analysis/export_negative_control.py` ships income-stratified cells as `null`
  unless `--unlock` is passed (used once, after M3).
- `analysis/negative_control_model.py` checkpoints its bootstrap to
  `negative_control_bootstrap_draws.jsonl`; delete that file to refit from
  scratch, otherwise a rerun resumes. Full run: ~14h on 6 workers.
- **Storm type is constant within a storm**, so a stratified model cannot
  estimate it. `fastcox` drops such columns; anything else must too, or
  Newton wanders and stalls (Amendment 11). This is what lifelines'
  "collinearity" error was really about.
- DuckDB `mode()` breaks ties at random. Never use it in the pipeline.
- Power is computed **before** fitting, on the analytic sample after
  non-varying strata are dropped — not on the assembled frame. Computing it on
  the frame overstates power by more than double and lets an underpowered null
  be reported as a null.
- Eleven amendments are recorded in `PREREGISTRATION.md`. Any further change goes
  in as a numbered amendment with its reason, never as a quiet edit.

---

## Traps that have already bitten, twice each

**Connecticut.** The eight old counties (`09001`–`09015`) were replaced by nine
planning regions (`09110`–`09190`) in 2022. EAGLE-I reports the old codes until
mid-2025 and both for five days in between. A naive FIPS join drops 3.6 million
people with no error. `analysis/coverage.py` reconciles superseded geographies;
`export_site_data.py` and `map_absence.py` load the **2023** boundary vintage
first and drop the old codes. This bug has been fixed three times in three
different files — check any new geometry code for it.

**MCC.csv cannot be divided by.** The shipped customer count is wrong for 83
counties covering 8 million people (Durham NC: 6,008 customers for 336,892
people). Always use `data/interim/county_denominator.parquet`, never
`eaglei_customers` directly.

**Three schemas in one archive.** 2023 renames the outage column to `sum`; 2024
adds `total_customers`. Read the header, never hardcode.

**`vercel.json` must declare `"framework": null`.** Not `"nextjs"`. With
`output: "export"` the build emits a plain static site into `out/` and never
writes `routes-manifest.json`; Vercel's Next builder looks for that manifest
inside `outputDirectory` and fails the production deploy. JSON takes no
comments and Vercel rejects unknown keys -- a `//` key is an invalid-config
error -- so the reason lives here instead of in the file.

**`null` is not zero.** 22 counties have unresolvable ownership. Rendering them
as 0 shades them "no cooperatives here" — the exact failure this project is
about.

---

## Environment

- Python: `.venv/Scripts/python.exe` (Windows). Always this, never system python.
- **npm and node do not work through Git Bash** — `'"node"' is not recognized`.
  Use the PowerShell tool for anything npm.
- Never pipe long-running output to `tail`; it buffers and you see nothing.
  Redirect to a file in the scratchpad instead.
- Everything must be **free**. No paid tiers, no paid APIs. See the
  `zero-budget-constraint` memory.

## Commands

```bash
python -m pytest tests                          # 36 invariant + fastcox tests
python analysis/coverage.py                     # M0 gate
python ingest/fetch_era5_quarters.py --field gust   # resume the fetch
cd web && npm run build                         # static export to web/out
```

## ERA5 fetching

Copernicus throttles per account and the penalty grows with cumulative
submissions. Quarterly requests work (44/field); yearly requests **fail** —
three of three, one dying during execution. Monthly works but pays the queue
132 times. Run **one field at a time, never chained**; the shell chain makes a
clean stop impossible. Current state and the resume command live in
`docs/FETCH_STATE.md`.

`.github/workflows/era5-fetch.yml` exists as an architecture artifact and is
**not executed** — the repo is private and 113 quarters is ~6,780 runner-minutes
against a 2,000-minute allowance.

## Repository conventions

- Chat transcripts and verbatim response dumps do **not** belong in the repo.
  Paste markdown into the conversation instead.
- `data/` and `web/public/data/` are git-ignored and regenerate from
  `ingest/` and `analysis/export_site_data.py`.
- Findings go in `FINDINGS.md` with the script that produced them named beside
  each figure; milestone summaries are `Blackstart_M*_Summary.md`.
- The frontend uses **plain SVG with d3**, not a charting library:
  `react-simple-maps` peers on React 16–18 and will not install against the
  React 19 this app ships. Recharts v2 has the same problem.
