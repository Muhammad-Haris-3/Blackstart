"""Which constructed events are admissible, and why the registered rule moved.

The pre-registration (§2) admits "only county-events whose county is observed in
EAGLE-I for the entire calendar month containing the event".

That rule cannot be evaluated. EAGLE-I writes a row only when somebody is out,
so a county with power all month is byte-for-byte identical to a county nobody
watched all month. "Observed for the entire month" is not a measurable
property, and registering it was a mistake -- recorded as Amendment 1 rather
than quietly reinterpreted.

What is measurable, and what replaces it:

  bracketed          The county produced observations in the month before and
                     the month after the event's month. Monitoring that
                     brackets the event is the best available evidence that it
                     was continuous through it. Among the 1,611 counties present
                     in at least 130 of the 134 panel months, the average count
                     of blank months is 0.38, so for well-covered counties a
                     blank month is genuinely rare rather than routine -- which
                     is what makes presence usable as a proxy at all.

  corroborated       The county appears again within 30 days after the event
                     ends. This is the sharper test and it targets the specific
                     failure that would bias the outcome: a county that stops
                     being scraped mid-outage produces an event that looks
                     restored when it was merely abandoned. The collector-wide
                     gaps are already flagged as censoring by events.py; this
                     catches the county-specific version, which nothing else
                     would.

Plus the registered geographic and temporal exclusions, each counted.

    python analysis/eligibility.py
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "blackstart.duckdb"
INTERIM = ROOT / "data" / "interim"
OUT = Path(__file__).resolve().parent / "eligibility_results.json"

# Coverage history shows 0% or step-change coverage for these, and there is no
# defensible customer denominator. Registered exclusion.
TERRITORY_PREFIX = ("72", "66", "60", "69", "78")

# The five days in 2025 where EAGLE-I reports Connecticut under both the old
# counties and the new planning regions. Registered exclusion.
CT_OVERLAP_START = "2025-05-29 00:00:00"
CT_OVERLAP_END = "2025-06-03 00:00:00"

CORROBORATION_DAYS = 30


def build_day_presence(con: duckdb.DuckDBPyConnection) -> None:
    """Distinct county-days with any observation.

    The corroboration test needs "did this county appear again after the event
    ended". Asking that per event against 249 million observation rows is a
    correlated scan and does not finish. Collapsing to distinct county-days
    first turns it into an ASOF join against a few million rows.

    Note this uses *all* observations, not just those above the event floor: a
    county reporting two customers out is still a county being watched, even
    though two customers is not an event.
    """
    con.execute("DROP TABLE IF EXISTS county_day_presence")
    con.execute(
        """
        CREATE TABLE county_day_presence AS
        SELECT fips, CAST(date_trunc('day', ts) AS DATE) AS day
        FROM outage_obs
        GROUP BY 1, 2
        """
    )


def build(
    con: duckdb.DuckDBPyConnection,
    src: str = "outage_events",
    dst: str = "event_eligibility",
) -> None:
    """Apply the registered exclusions.

    `src`/`dst` default to the primary tables, so the pre-registered path is
    unchanged. analysis/robustness.py passes variant tables to re-run the
    exclusions against an alternative segmentation without disturbing them.
    """
    con.execute(f"DROP TABLE IF EXISTS {dst}")
    con.execute(
        f"""
        CREATE TABLE {dst} AS
        WITH ev AS (
            SELECT e.*,
                   CAST(year(e.start_ts) AS INTEGER) * 100 + month(e.start_ts) AS ym
            FROM {src} e
        ),
        pres AS (
            SELECT fips, CAST(year AS INTEGER) * 100 + month AS ym
            FROM county_month_presence
        ),
        -- The panel's own month list, so the bracketing rule does not penalise
        -- an event in the first or last month of the archive for the absence of
        -- a month that does not exist.
        panel AS (SELECT DISTINCT ym FROM pres),
        bounds AS (SELECT min(ym) AS ym_min, max(ym) AS ym_max FROM panel),
        prev_next AS (
            SELECT ev.fips, ev.event_seq, ev.ym,
                   -- Calendar arithmetic on a YYYYMM integer: December wraps.
                   CASE WHEN ev.ym % 100 = 1 THEN ev.ym - 100 + 11 ELSE ev.ym - 1 END AS ym_prev,
                   CASE WHEN ev.ym % 100 = 12 THEN ev.ym + 100 - 11 ELSE ev.ym + 1 END AS ym_next
            FROM ev
        )
        SELECT
            e.fips,
            e.event_seq,
            e.start_ts,
            e.end_ts,
            e.peak_tick,
            e.span_hours,
            e.restore_hours_from_peak,
            e.peak_customers_out,
            e.peak_frac_customers,
            e.county_customers,
            e.customer_hours,
            e.left_censored,
            e.right_censored,
            CAST(year(e.start_ts) AS INTEGER) AS year,

            (CAST(year(e.start_ts) AS INTEGER) >= 2015)               AS in_period,
            (substr(e.fips, 1, 2) NOT IN {TERRITORY_PREFIX})          AS not_territory,
            NOT (substr(e.fips, 1, 2) = '09'
                 AND e.start_ts >= TIMESTAMP '{CT_OVERLAP_START}'
                 AND e.start_ts <  TIMESTAMP '{CT_OVERLAP_END}')      AS not_ct_overlap,

            (pn.ym_prev < b.ym_min OR pp.fips IS NOT NULL)            AS has_prev_month,
            (pn.ym_next > b.ym_max OR pnx.fips IS NOT NULL)           AS has_next_month,

            (nxt.next_day IS NOT NULL
             AND nxt.next_day <= CAST(e.end_ts AS DATE)
                                 + INTERVAL '{CORROBORATION_DAYS}' DAY)   AS corroborated
        FROM ev e
        JOIN prev_next pn ON pn.fips = e.fips AND pn.event_seq = e.event_seq
        CROSS JOIN bounds b
        LEFT JOIN pres pp  ON pp.fips  = e.fips AND pp.ym  = pn.ym_prev
        LEFT JOIN pres pnx ON pnx.fips = e.fips AND pnx.ym = pn.ym_next
        LEFT JOIN (
            -- First day on which each county reappears after each of its own
            -- observed days. Computed once per county-day, not once per event.
            SELECT fips, day, lead(day) OVER (PARTITION BY fips ORDER BY day) AS next_day
            FROM county_day_presence
        ) nxt ON nxt.fips = e.fips AND nxt.day = CAST(e.end_ts AS DATE)
        """
    )

    con.execute(f"ALTER TABLE {dst} ADD COLUMN bracketed BOOLEAN")
    con.execute(f"UPDATE {dst} SET bracketed = has_prev_month AND has_next_month")

    con.execute(f"ALTER TABLE {dst} ADD COLUMN eligible BOOLEAN")
    con.execute(
        f"""
        UPDATE {dst}
        SET eligible = in_period AND not_territory AND not_ct_overlap
                       AND bracketed AND (corroborated OR right_censored)
        """
    )


def summarise(con: duckdb.DuckDBPyConnection) -> dict:
    total = con.execute("SELECT count(*) FROM event_eligibility").fetchone()[0]

    steps = []
    filters = [
        ("all constructed events", "TRUE"),
        ("in period (2015 onward)", "in_period"),
        ("not a territory", "in_period AND not_territory"),
        (
            "not in the Connecticut overlap",
            "in_period AND not_territory AND not_ct_overlap",
        ),
        (
            "monitoring brackets the event",
            "in_period AND not_territory AND not_ct_overlap AND bracketed",
        ),
        (
            "restoration corroborated (or censored)",
            "in_period AND not_territory AND not_ct_overlap AND bracketed "
            "AND (corroborated OR right_censored)",
        ),
    ]
    prev = None
    for label, cond in filters:
        row = con.execute(
            f"""
            SELECT count(*), count(DISTINCT fips),
                   median(restore_hours_from_peak),
                   sum(CASE WHEN right_censored THEN 1 ELSE 0 END)
            FROM event_eligibility WHERE {cond}
            """
        ).fetchone()
        steps.append(
            {
                "step": label,
                "events": int(row[0]),
                "counties": int(row[1]),
                "removed": None if prev is None else int(prev - row[0]),
                "pct_of_all": round(100 * row[0] / total, 2),
                "median_restore_hours": round(float(row[2] or 0), 2),
                "right_censored": int(row[3] or 0),
            }
        )
        prev = row[0]

    elig = con.execute(
        """
        SELECT count(*), count(DISTINCT fips),
               sum(CASE WHEN right_censored THEN 1 ELSE 0 END),
               sum(CASE WHEN left_censored THEN 1 ELSE 0 END),
               median(restore_hours_from_peak),
               quantile_cont(restore_hours_from_peak, 0.90),
               quantile_cont(restore_hours_from_peak, 0.99),
               max(restore_hours_from_peak),
               sum(customer_hours)
        FROM event_eligibility WHERE eligible
        """
    ).fetchone()

    by_year = [
        {
            "year": int(r[0]),
            "events": int(r[1]),
            "counties": int(r[2]),
            "median_restore_hours": round(float(r[3] or 0), 2),
            "p90_restore_hours": round(float(r[4] or 0), 2),
            "pct_right_censored": round(100 * float(r[5] or 0), 3),
        }
        for r in con.execute(
            """
            SELECT year, count(*), count(DISTINCT fips),
                   median(restore_hours_from_peak),
                   quantile_cont(restore_hours_from_peak, 0.90),
                   avg(CASE WHEN right_censored THEN 1.0 ELSE 0.0 END)
            FROM event_eligibility WHERE eligible GROUP BY year ORDER BY year
            """
        ).fetchall()
    ]

    dropped_uncorroborated = con.execute(
        """
        SELECT count(*), count(DISTINCT fips), median(restore_hours_from_peak)
        FROM event_eligibility
        WHERE in_period AND not_territory AND not_ct_overlap AND bracketed
          AND NOT corroborated AND NOT right_censored
        """
    ).fetchone()

    return {
        "run_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "corroboration_days": CORROBORATION_DAYS,
        "funnel": steps,
        "eligible": {
            "events": int(elig[0]),
            "counties": int(elig[1]),
            "right_censored": int(elig[2]),
            "left_truncated": int(elig[3]),
            "pct_right_censored": round(100 * elig[2] / max(elig[0], 1), 3),
            "median_restore_hours": round(float(elig[4] or 0), 2),
            "p90_restore_hours": round(float(elig[5] or 0), 2),
            "p99_restore_hours": round(float(elig[6] or 0), 2),
            "max_restore_hours": round(float(elig[7] or 0), 1),
            "total_customer_hours": float(elig[8] or 0),
        },
        "by_year": by_year,
        "dropped_as_uncorroborated": {
            "events": int(dropped_uncorroborated[0]),
            "counties": int(dropped_uncorroborated[1]),
            "median_restore_hours": round(float(dropped_uncorroborated[2] or 0), 2),
            "note": (
                "Events whose county never reappears within 30 days. Their "
                "endings are unverifiable -- the county may have been restored "
                "or may simply have stopped being scraped."
            ),
        },
    }


def main() -> int:
    con = duckdb.connect(str(DB))
    con.execute("PRAGMA threads=4")
    print("building county-day presence ...", flush=True)
    started = time.time()
    build_day_presence(con)
    print(f"  ({time.time() - started:.1f}s)", flush=True)

    print("building eligibility flags ...", flush=True)
    started = time.time()
    build(con)
    print(f"  ({time.time() - started:.1f}s)", flush=True)

    results = summarise(con)
    con.execute(
        f"COPY (SELECT * FROM event_eligibility) TO "
        f"'{(INTERIM / 'event_eligibility.parquet').as_posix()}' (FORMAT PARQUET)"
    )
    con.close()
    OUT.write_text(json.dumps(results, indent=2, default=str) + "\n")

    print(f"\n{'step':40}{'events':>12}{'removed':>11}{'counties':>10}{'median h':>10}")
    for s in results["funnel"]:
        rm = "" if s["removed"] is None else f"{s['removed']:>11,}"
        print(
            f"{s['step']:40}{s['events']:>12,}{rm:>11}{s['counties']:>10,}"
            f"{s['median_restore_hours']:>10.2f}"
        )

    e = results["eligible"]
    print(
        f"\neligible: {e['events']:,} events across {e['counties']:,} counties\n"
        f"  restoration from peak: median {e['median_restore_hours']}h  "
        f"p90 {e['p90_restore_hours']}h  p99 {e['p99_restore_hours']}h  "
        f"max {e['max_restore_hours']}h\n"
        f"  right-censored {e['right_censored']:,} ({e['pct_right_censored']}%)  "
        f"left-truncated {e['left_truncated']:,}"
    )
    d = results["dropped_as_uncorroborated"]
    print(
        f"  dropped as uncorroborated: {d['events']:,} events "
        f"(median {d['median_restore_hours']}h)"
    )
    print(f"\nresults -> {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
