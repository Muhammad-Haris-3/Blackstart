"""Construct outage events from a counter that never mentions events.

EAGLE-I is not a list of outages. It is a sparse counter: one row per county
per 15-minute tick, existing only while somebody was out. The unit this project
needs -- "an outage began here, peaked here, and was restored here" -- does not
exist in the file and has to be built. Every number downstream inherits the
choices made in this module, so the choices are parameters, the sweep over them
is a deliverable, and nothing is hardcoded.

Three things this gets right that a naive segmentation gets wrong:

  Gaps in the collector are not gaps in the outage. There are 15-minute stamps
  where no county in America reported anything. Splitting a county's run at
  those stamps would manufacture two short outages out of one long one, and
  would do it preferentially during large events, which is when the collector
  is most likely to fall over. Runs are therefore measured in *live ticks*
  from the national tick calendar, not in wall-clock time.

  An event interrupted by a collection gap has an unknown end. It is not a
  short outage. It is a censored observation, flagged as such here so that M3
  can treat it as censored rather than quietly averaging in a duration that
  was never observed.

  The grid is 15 minutes, so no duration is known more precisely than that.
  Restoration times are interval-censored by construction, and the interval is
  recorded rather than papered over with a midpoint.

    python analysis/events.py                   # default parameters + sweep
    python analysis/events.py --no-sweep
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "blackstart.duckdb"
INTERIM = ROOT / "data" / "interim"
OUT = Path(__file__).resolve().parent / "event_results.json"

TICK_MINUTES = 15

# Defaults, stated here so the pre-registration can name them and the sweep can
# argue with them. None of these are obviously right; that is the point.
DEFAULTS = {
    # A single customer out is a fuse, not an outage. Floor is whichever is
    # larger: an absolute count, or a share of the county's customers.
    "min_customers": 25,
    "min_frac_customers": 0.005,
    # How many consecutive live ticks below the floor are tolerated inside one
    # event before it is called two events. One tick = 15 minutes.
    "gap_tolerance_ticks": 2,
    # Events shorter than this are dropped as noise rather than analysed.
    "min_duration_ticks": 2,
}


def build_tick_index(con: duckdb.DuckDBPyConnection) -> None:
    """Number the stamps the collector actually produced.

    This is what makes a collection outage distinguishable from a restored
    county: consecutive tick numbers mean consecutive observations, whatever
    the wall clock says happened in between.
    """
    con.execute("DROP TABLE IF EXISTS tick_index")
    con.execute(
        """
        CREATE TABLE tick_index AS
        SELECT ts,
               row_number() OVER (ORDER BY ts) AS tick_no,
               counties_reporting
        FROM tick_calendar
        """
    )
    con.execute("CREATE INDEX IF NOT EXISTS tick_index_ts ON tick_index(ts)")

    # A tick is "after a gap" if the previous stamp is more than one tick of
    # wall-clock away. Events touching these are censored.
    con.execute("DROP TABLE IF EXISTS tick_gap_flags")
    con.execute(
        f"""
        CREATE TABLE tick_gap_flags AS
        SELECT tick_no, ts,
               COALESCE(
                 date_diff('minute', lag(ts) OVER (ORDER BY tick_no), ts) > {TICK_MINUTES},
                 TRUE
               ) AS follows_gap,
               COALESCE(
                 date_diff('minute', ts, lead(ts) OVER (ORDER BY tick_no)) > {TICK_MINUTES},
                 TRUE
               ) AS precedes_gap
        FROM tick_index
        """
    )


def segment(con: duckdb.DuckDBPyConnection, params: dict, table: str = "outage_events") -> None:
    """Cut each county's series into events under one parameter set."""
    con.execute(f"DROP TABLE IF EXISTS {table}")
    con.execute(
        f"""
        CREATE TABLE {table} AS
        WITH obs AS (
            SELECT o.fips, o.customers_out, t.tick_no, o.ts,
                   COALESCE(c.eaglei_customers, 0) AS county_customers
            FROM outage_obs o
            JOIN tick_index t USING (ts)
            LEFT JOIN county_customers c ON c.fips = o.fips
            WHERE o.customers_out >= {params['min_customers']}
              AND (
                    COALESCE(c.eaglei_customers, 0) = 0
                 OR o.customers_out >= {params['min_frac_customers']} * c.eaglei_customers
              )
        ),
        marked AS (
            SELECT *,
                   CASE
                     WHEN tick_no - lag(tick_no) OVER (PARTITION BY fips ORDER BY tick_no)
                          <= {params['gap_tolerance_ticks'] + 1}
                     THEN 0 ELSE 1
                   END AS is_new
            FROM obs
        ),
        grouped AS (
            SELECT *,
                   sum(is_new) OVER (PARTITION BY fips ORDER BY tick_no
                                     ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)
                   AS event_seq
            FROM marked
        ),
        agg AS (
            SELECT
                fips,
                event_seq,
                min(tick_no)                                   AS start_tick,
                max(tick_no)                                   AS end_tick,
                min(ts)                                        AS start_ts,
                max(ts)                                        AS end_ts,
                count(*)                                       AS ticks_observed,
                max(tick_no) - min(tick_no) + 1                AS span_ticks,
                max(customers_out)                             AS peak_customers_out,
                sum(customers_out)                             AS customer_ticks,
                any_value(county_customers)                    AS county_customers,
                arg_max(tick_no, customers_out)                AS peak_tick
            FROM grouped
            GROUP BY fips, event_seq
        )
        SELECT
            a.*,
            (a.span_ticks * {TICK_MINUTES}) / 60.0            AS span_hours,
            (a.customer_ticks * {TICK_MINUTES}) / 60.0        AS customer_hours,
            CASE WHEN a.county_customers > 0
                 THEN a.peak_customers_out * 1.0 / a.county_customers END
                                                              AS peak_frac_customers,
            (a.end_tick - a.peak_tick) * {TICK_MINUTES} / 60.0 AS restore_hours_from_peak,
            gs.follows_gap                                    AS left_censored,
            ge.precedes_gap                                   AS right_censored
        FROM agg a
        LEFT JOIN tick_gap_flags gs ON gs.tick_no = a.start_tick
        LEFT JOIN tick_gap_flags ge ON ge.tick_no = a.end_tick
        WHERE a.span_ticks >= {params['min_duration_ticks']}
        """
    )


def describe(con: duckdb.DuckDBPyConnection, table: str = "outage_events") -> dict:
    row = con.execute(
        f"""
        SELECT count(*),
               count(DISTINCT fips),
               sum(CASE WHEN left_censored OR right_censored THEN 1 ELSE 0 END),
               median(span_hours),
               quantile_cont(span_hours, 0.90),
               quantile_cont(span_hours, 0.99),
               max(span_hours),
               sum(customer_hours),
               median(peak_customers_out),
               -- The registered outcome. The sweep exists to show whether the
               -- analyst's threshold moves it, so it has to be the thing
               -- measured, not a correlate of it.
               median(restore_hours_from_peak),
               quantile_cont(restore_hours_from_peak, 0.90),
               avg(CASE WHEN restore_hours_from_peak = 0 THEN 1.0 ELSE 0.0 END)
        FROM {table}
        """
    ).fetchone()
    n = row[0]
    return {
        "events": int(n),
        "counties": int(row[1]),
        "censored_events": int(row[2] or 0),
        "pct_censored": round(100 * (row[2] or 0) / n, 2) if n else 0.0,
        "median_span_hours": round(float(row[3] or 0), 2),
        "p90_span_hours": round(float(row[4] or 0), 2),
        "p99_span_hours": round(float(row[5] or 0), 2),
        "max_span_hours": round(float(row[6] or 0), 1),
        "total_customer_hours": float(row[7] or 0),
        "median_peak_customers_out": float(row[8] or 0),
        "median_restore_hours": round(float(row[9] or 0), 2),
        "p90_restore_hours": round(float(row[10] or 0), 2),
        "pct_at_grid_floor": round(100 * float(row[11] or 0), 2),
    }


def duration_histogram(con: duckdb.DuckDBPyConnection) -> list[dict]:
    rows = con.execute(
        """
        SELECT bucket, count(*) AS n FROM (
            SELECT CASE
                WHEN span_hours < 1 THEN '00 under 1h'
                WHEN span_hours < 2 THEN '01 1-2h'
                WHEN span_hours < 4 THEN '02 2-4h'
                WHEN span_hours < 8 THEN '03 4-8h'
                WHEN span_hours < 24 THEN '04 8-24h'
                WHEN span_hours < 72 THEN '05 1-3d'
                WHEN span_hours < 168 THEN '06 3-7d'
                ELSE '07 over 7d' END AS bucket
            FROM outage_events
        ) GROUP BY 1 ORDER BY 1
        """
    ).fetchall()
    total = sum(n for _, n in rows) or 1
    return [
        {"bucket": b[3:], "n": int(n), "pct": round(100 * n / total, 2)} for b, n in rows
    ]


def sweep(con: duckdb.DuckDBPyConnection) -> list[dict]:
    """How much of the answer is the analyst's choice?

    If the event count and the median duration move by an order of magnitude
    across defensible parameter settings, then no restoration-time claim built
    on one setting means anything without this table beside it.
    """
    grid = []
    for gap in (1, 2, 4):
        for min_cust in (10, 25, 100):
            for min_frac in (0.0, 0.005, 0.02):
                grid.append(
                    {
                        "min_customers": min_cust,
                        "min_frac_customers": min_frac,
                        "gap_tolerance_ticks": gap,
                        "min_duration_ticks": DEFAULTS["min_duration_ticks"],
                    }
                )
    results = []
    for i, params in enumerate(grid, 1):
        segment(con, params, table="sweep_events")
        d = describe(con, "sweep_events")
        results.append({**params, **d})
        print(
            f"  [{i:2}/{len(grid)}] gap={params['gap_tolerance_ticks']} "
            f"min={params['min_customers']:>3} frac={params['min_frac_customers']:<5} "
            f"-> {d['events']:>9,} ev  span {d['median_span_hours']:>5.2f}h  "
            f"restore {d['median_restore_hours']:>5.2f}h  "
            f"floor {d['pct_at_grid_floor']:>5.2f}%",
            flush=True,
        )
    con.execute("DROP TABLE IF EXISTS sweep_events")
    return results


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-sweep", action="store_true")
    args = ap.parse_args()

    con = duckdb.connect(str(DB))

    # County customer counts, needed for the relative threshold. Taken from the
    # repaired denominator rather than MCC as shipped: MCC lists Durham County,
    # North Carolina with 6,008 customers against a population of 336,892, and
    # a relative threshold built on that would never trigger there.
    denom_path = INTERIM / "county_denominator.parquet"
    if denom_path.exists():
        cov = pd.read_parquet(denom_path)[["fips", "customers"]].rename(
            columns={"customers": "eaglei_customers"}
        )
    else:
        raise SystemExit(
            "run ingest/denominator.py first -- MCC.csv alone is not a safe "
            "denominator for 83 counties covering 8.0 million people"
        )
    con.execute("DROP TABLE IF EXISTS county_customers")
    con.execute("CREATE TABLE county_customers AS SELECT * FROM cov")

    print("building tick index ...", flush=True)
    build_tick_index(con)

    print("segmenting at default parameters ...", flush=True)
    started = time.time()
    segment(con, DEFAULTS)
    default = describe(con)
    default["seconds"] = round(time.time() - started, 1)

    results = {
        "run_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "tick_minutes": TICK_MINUTES,
        "defaults": DEFAULTS,
        "at_defaults": default,
        "duration_histogram": duration_histogram(con),
    }

    if not args.no_sweep:
        print("sweeping parameters ...", flush=True)
        results["sweep"] = sweep(con)
        ev = [r["events"] for r in results["sweep"]]
        med = [r["median_span_hours"] for r in results["sweep"]]
        rest = [r["median_restore_hours"] for r in results["sweep"]]
        results["sweep_spread"] = {
            "events_min": min(ev),
            "events_max": max(ev),
            "events_ratio": round(max(ev) / max(min(ev), 1), 2),
            "median_span_hours_min": min(med),
            "median_span_hours_max": max(med),
            "median_span_hours_ratio": round(max(med) / max(min(med), 1e-9), 2),
            "median_restore_hours_min": min(rest),
            "median_restore_hours_max": max(rest),
            "median_restore_hours_ratio": round(max(rest) / max(min(rest), 1e-9), 2),
        }

    con.execute(
        f"COPY outage_events TO '{(INTERIM / 'outage_events.parquet').as_posix()}' (FORMAT PARQUET)"
    )
    con.close()
    OUT.write_text(json.dumps(results, indent=2, default=str) + "\n")

    d = results["at_defaults"]
    print(
        f"\n{d['events']:,} events across {d['counties']:,} counties  "
        f"({d['seconds']}s)\n"
        f"  median span {d['median_span_hours']}h   p90 {d['p90_span_hours']}h   "
        f"p99 {d['p99_span_hours']}h   max {d['max_span_hours']}h\n"
        f"  censored by a collection gap: {d['censored_events']:,} "
        f"({d['pct_censored']}%)"
    )
    print("\n  duration distribution")
    for b in results["duration_histogram"]:
        print(f"    {b['bucket']:<10} {b['n']:>9,}  {b['pct']:>5.2f}%  "
              f"{'#' * int(b['pct'] / 2)}")
    if "sweep_spread" in results:
        s = results["sweep_spread"]
        print(
            f"\n  across 27 defensible parameter sets:\n"
            f"    events         {s['events_min']:,} - {s['events_max']:,} "
            f"({s['events_ratio']}x)\n"
            f"    median span    {s['median_span_hours_min']} - "
            f"{s['median_span_hours_max']}h ({s['median_span_hours_ratio']}x)\n"
            f"    median restore {s['median_restore_hours_min']} - "
            f"{s['median_restore_hours_max']}h ({s['median_restore_hours_ratio']}x)"
        )
    print(f"\nresults -> {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
