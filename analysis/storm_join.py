"""Join constructed outage events to the storms that plausibly caused them.

There is no key. EAGLE-I gives a county and a UTC instant; Storm Events gives a
county-or-zone and a local timestamp with a standard-time offset. The join is
therefore a decision about tolerance, and a decision about tolerance made after
seeing the answer is not a join, it is a knob. Both the primary window and the
sensitivity set were fixed in PREREGISTRATION.md §4 before this file existed:

    primary      episode begin - 6h   to   episode end + 24h
    sensitivity  -3h/+12h  and  -12h/+48h
    clock        local standard time primary, daylight reading as sensitivity

The asymmetry is deliberate and was registered with a reason: an outage can
begin slightly before a storm episode is formally logged, but restoration
routinely continues for a day after the weather has passed. A symmetric window
would systematically drop the long restorations, which are the entire subject
of this project.

    python analysis/storm_join.py
    python analysis/storm_join.py --windows-only     # sensitivity table only
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "blackstart.duckdb"
INTERIM = ROOT / "data" / "interim"
OUT = Path(__file__).resolve().parent / "storm_join_results.json"

# (label, hours before episode begin, hours after episode end)
WINDOWS = [
    ("primary_6_24", 6, 24),
    ("tight_3_12", 3, 12),
    ("loose_12_48", 12, 48),
]

# Registered primary reading of the Storm Events clock. "std" treats the filed
# local time as local standard time all year; "dst" assumes summer events
# follow local clocks. The ambiguity touches 65.6% of the storm panel, so the
# primary result has to survive both.
CLOCKS = ["std", "dst"]


def build_episodes(con: duckdb.DuckDBPyConnection) -> None:
    """Episode extent in UTC, under both readings of the local clock.

    An episode is NOAA's own grouping of events that share a weather system, so
    it is the right unit: a derecho is one episode and forty county-level
    thunderstorm-wind events. Matching an outage to the episode rather than to
    a single event avoids arbitrarily attributing a county's outage to whichever
    of forty simultaneous events happens to be listed first.
    """
    con.execute("DROP TABLE IF EXISTS storm_episode_extent")
    con.execute(
        """
        CREATE TABLE storm_episode_extent AS
        WITH ev AS (
            SELECT * FROM storm_events
            WHERE episode_id IS NOT NULL
              AND begin_utc_std IS NOT NULL AND end_utc_std IS NOT NULL
        ),
        -- Most frequent type, ties broken alphabetically (Amendment 10).
        -- mode() picked either tied type, differently between runs.
        modal AS (
            SELECT episode_id, first(event_type ORDER BY k DESC, event_type) AS modal_event_type
            FROM (SELECT episode_id, event_type, count(*) AS k FROM ev GROUP BY ALL)
            GROUP BY episode_id
        )
        SELECT
            episode_id,
            min(begin_utc_std) AS begin_std,
            max(end_utc_std)   AS end_std,
            min(begin_utc_dst) AS begin_dst,
            max(end_utc_dst)   AS end_dst,
            count(*)           AS n_events,
            min(state)         AS any_state,
            any_value(m.modal_event_type) AS modal_event_type
        FROM ev JOIN modal m USING (episode_id)
        GROUP BY episode_id
        """
    )

    # Which counties an episode touches, via the zone expansion built in M2's
    # ingest step. A county enters through any of the episode's events.
    con.execute("DROP TABLE IF EXISTS storm_episode_county")
    con.execute(
        """
        CREATE TABLE storm_episode_county AS
        SELECT DISTINCT episode_id, fips
        FROM storm_event_county
        WHERE episode_id IS NOT NULL AND fips IS NOT NULL
        """
    )


def build_event_peaks(
    con: duckdb.DuckDBPyConnection,
    src: str = "event_eligibility",
    dst: str = "eligible_event_peaks",
) -> None:
    """Eligible outage events with their peak instant as a timestamp.

    The peak, not the start, is the matching instant: the pre-registered
    outcome is measured from peak, and the start of an outage is contaminated
    by the storm still arriving.
    """
    con.execute(f"DROP TABLE IF EXISTS {dst}")
    con.execute(
        f"""
        CREATE TABLE {dst} AS
        SELECT
            g.fips,
            g.event_seq,
            g.start_ts,
            g.end_ts,
            t.ts AS peak_ts,
            g.span_hours,
            g.restore_hours_from_peak,
            g.peak_customers_out,
            g.peak_frac_customers,
            g.customer_hours,
            g.left_censored,
            g.right_censored,
            g.year
        FROM {src} g
        JOIN tick_index t ON t.tick_no = g.peak_tick
        WHERE g.eligible
        """
    )


def match(
    con: duckdb.DuckDBPyConnection,
    clock: str,
    before: int,
    after: int,
    table: str,
    peaks: str = "eligible_event_peaks",
) -> None:
    """Match each eligible event to episodes whose window contains its peak.

    An event can fall inside several episodes' windows -- storms overlap. The
    registered tie-break is the episode whose window centre is nearest the peak,
    and the multiply-matched count is reported rather than hidden.
    """
    b, e = f"begin_{clock}", f"end_{clock}"
    con.execute(f"DROP TABLE IF EXISTS {table}")
    con.execute(
        f"""
        CREATE TABLE {table} AS
        WITH cand AS (
            SELECT
                p.fips, p.event_seq, p.peak_ts, p.restore_hours_from_peak,
                p.peak_frac_customers, p.peak_customers_out, p.customer_hours,
                p.right_censored, p.left_censored, p.year,
                x.episode_id, x.{b} AS ep_begin, x.{e} AS ep_end,
                x.modal_event_type, x.n_events,
                abs(date_diff('minute',
                    p.peak_ts,
                    x.{b} + (x.{e} - x.{b}) / 2
                )) AS dist_to_centre
            FROM {peaks} p
            JOIN storm_episode_county sc ON sc.fips = p.fips
            JOIN storm_episode_extent x  ON x.episode_id = sc.episode_id
            WHERE p.peak_ts >= x.{b} - INTERVAL '{before}' HOUR
              AND p.peak_ts <= x.{e} + INTERVAL '{after}' HOUR
        ),
        ranked AS (
            SELECT *,
                   row_number() OVER (
                       PARTITION BY fips, event_seq ORDER BY dist_to_centre, episode_id
                   ) AS rn,
                   count(*) OVER (PARTITION BY fips, event_seq) AS n_candidate_episodes
            FROM cand
        )
        SELECT * EXCLUDE (rn) FROM ranked WHERE rn = 1
        """
    )


def describe(con: duckdb.DuckDBPyConnection, table: str) -> dict:
    total = con.execute("SELECT count(*) FROM eligible_event_peaks").fetchone()[0]
    row = con.execute(
        f"""
        SELECT count(*), count(DISTINCT fips), count(DISTINCT episode_id),
               median(restore_hours_from_peak),
               quantile_cont(restore_hours_from_peak, 0.90),
               quantile_cont(restore_hours_from_peak, 0.99),
               avg(CASE WHEN restore_hours_from_peak = 0 THEN 1.0 ELSE 0.0 END),
               avg(CASE WHEN n_candidate_episodes > 1 THEN 1.0 ELSE 0.0 END),
               sum(customer_hours)
        FROM {table}
        """
    ).fetchone()
    n = row[0] or 0
    return {
        "matched_events": int(n),
        "pct_of_eligible": round(100 * n / max(total, 1), 2),
        "counties": int(row[1] or 0),
        "episodes": int(row[2] or 0),
        "median_restore_hours": round(float(row[3] or 0), 2),
        "p90_restore_hours": round(float(row[4] or 0), 2),
        "p99_restore_hours": round(float(row[5] or 0), 2),
        "pct_at_grid_floor": round(100 * float(row[6] or 0), 2),
        "pct_multiply_matched": round(100 * float(row[7] or 0), 2),
        "total_customer_hours": float(row[8] or 0),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--windows-only", action="store_true")
    args = ap.parse_args()

    con = duckdb.connect(str(DB))
    con.execute("PRAGMA threads=4")

    if not args.windows_only:
        print("building episode extents ...", flush=True)
        build_episodes(con)
        print("building eligible event peaks ...", flush=True)
        build_event_peaks(con)

    results: dict = {
        "run_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "windows": {f"{lab}": {"hours_before": b, "hours_after": a} for lab, b, a in WINDOWS},
        "primary": "primary_6_24 / std",
        "matches": {},
    }

    unmatched_baseline = None
    for label, before, after in WINDOWS:
        for clock in CLOCKS:
            key = f"{label}__{clock}"
            table = "storm_matched" if (label, clock) == ("primary_6_24", "std") else "tmp_match"
            print(f"  matching {key} ...", flush=True)
            started = time.time()
            match(con, clock, before, after, table)
            d = describe(con, table)
            d["seconds"] = round(time.time() - started, 1)
            results["matches"][key] = d
            if key == "primary_6_24__std":
                unmatched_baseline = d
            if table == "tmp_match":
                con.execute("DROP TABLE IF EXISTS tmp_match")

    # What the join removes. The pre-registration predicted (Amendment 2) that
    # the storm join would thin the mass of events sitting at the 15-minute
    # measurement floor. Reported here as met or not met, either way.
    elig = con.execute(
        """
        SELECT count(*), avg(CASE WHEN restore_hours_from_peak = 0 THEN 1.0 ELSE 0.0 END),
               median(restore_hours_from_peak)
        FROM eligible_event_peaks
        """
    ).fetchone()
    results["amendment_2_check"] = {
        "prediction": (
            "the storm join thins the mass of events at the 15-minute floor"
        ),
        "floor_pct_before_join": round(100 * float(elig[1] or 0), 2),
        "floor_pct_after_join": unmatched_baseline["pct_at_grid_floor"],
        "median_restore_before": round(float(elig[2] or 0), 2),
        "median_restore_after": unmatched_baseline["median_restore_hours"],
        "met": bool(
            unmatched_baseline["pct_at_grid_floor"] < 100 * float(elig[1] or 0)
        ),
    }

    con.execute(
        f"COPY (SELECT * FROM storm_matched) TO "
        f"'{(INTERIM / 'storm_matched_events.parquet').as_posix()}' (FORMAT PARQUET)"
    )
    con.close()
    OUT.write_text(json.dumps(results, indent=2, default=str) + "\n")

    print(
        f"\n{'window / clock':22}{'matched':>11}{'% elig':>8}{'counties':>10}"
        f"{'episodes':>10}{'med h':>8}{'p90 h':>8}{'multi%':>8}"
    )
    for key, d in results["matches"].items():
        print(
            f"{key:22}{d['matched_events']:>11,}{d['pct_of_eligible']:>8.1f}"
            f"{d['counties']:>10,}{d['episodes']:>10,}"
            f"{d['median_restore_hours']:>8.2f}{d['p90_restore_hours']:>8.2f}"
            f"{d['pct_multiply_matched']:>8.1f}"
        )
    a = results["amendment_2_check"]
    print(
        f"\nAmendment 2 check: floor {a['floor_pct_before_join']}% -> "
        f"{a['floor_pct_after_join']}%, median restore "
        f"{a['median_restore_before']}h -> {a['median_restore_after']}h "
        f"({'met' if a['met'] else 'NOT met'})"
    )
    print(f"\nresults -> {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
