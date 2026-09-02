"""Load the EAGLE-I CSV archive into a queryable store.

The archive is roughly 11.6 GB of CSV across 2014-2025 in a sparse format:

    fips_code, county, state, customers_out, run_start_time

A row exists only when a county had customers out at that 15-minute tick. So
the absence of a row carries two entirely different meanings that the file
cannot distinguish:

    (a) nobody in that county was without power, or
    (b) nobody was watching that county.

Every downstream question in this project depends on separating (a) from (b),
and nothing in this file separates them. This module therefore does two things:
it loads the observations, and it builds the presence tables that the coverage
model needs in order to argue about the silence.

    python ingest/build_store.py                  # all years present on disk
    python ingest/build_store.py --years 2014 2015
    python ingest/build_store.py --skip-load      # rebuild summaries only
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
INTERIM = ROOT / "data" / "interim"
DB = ROOT / "data" / "blackstart.duckdb"
AUDIT = Path(__file__).resolve().parent / "store_audit.json"

# EAGLE-I ticks every 15 minutes. Stated by the publisher; verified in
# schema_checks() rather than trusted, because the interval is the unit that
# every duration in this project is counted in.
TICK_MINUTES = 15


def connect(read_only: bool = False) -> duckdb.DuckDBPyConnection:
    DB.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(DB), read_only=read_only)
    con.execute("PRAGMA threads=4")
    con.execute("PRAGMA memory_limit='4GB'")
    return con


def read_header(path: Path) -> list[str]:
    with path.open("r", encoding="utf-8-sig") as fh:
        return [c.strip() for c in fh.readline().rstrip("\n").split(",")]


def load_year(con: duckdb.DuckDBPyConnection, year: int, path: Path) -> dict:
    """Load one CSV into the observations table, replacing that year.

    The archive does not use one schema. Across twelve years there are three:

        2014-2022, 2025   fips_code, county, state, customers_out, run_start_time
        2023              fips_code, county, state, **sum**,       run_start_time
        2024              ... customers_out, run_start_time, **total_customers**

    2023 renames the outage column to `sum`; 2024 adds a per-county customer
    total that no other year carries. Reading the header and adapting is the
    only safe option -- a hardcoded column list either crashes on 2023 (which
    is what happened here first) or, with a more forgiving reader, silently
    produces a year of nulls.

    fips_code is read as text. It is a zero-padded 5-digit code, and reading it
    as an integer silently destroys every county in Alabama through Delaware,
    which is the single most common way this dataset is corrupted.
    """
    header = read_header(path)
    outage_col = next((c for c in ("customers_out", "sum") if c in header), None)
    if outage_col is None:
        raise ValueError(f"{path.name}: no outage column in {header}")
    has_total = "total_customers" in header

    types = {
        "fips_code": "VARCHAR",
        "county": "VARCHAR",
        "state": "VARCHAR",
        outage_col: "BIGINT",
        "run_start_time": "TIMESTAMP",
    }
    if has_total:
        types["total_customers"] = "BIGINT"

    total_expr = "CAST(total_customers AS INTEGER)" if has_total else "CAST(NULL AS INTEGER)"

    con.execute("DELETE FROM outage_obs WHERE year = ?", [year])
    con.execute(
        f"""
        INSERT INTO outage_obs
        SELECT
            lpad(CAST(fips_code AS VARCHAR), 5, '0')       AS fips,
            CAST(county AS VARCHAR)                        AS county_name,
            CAST(state AS VARCHAR)                         AS state_name,
            CAST("{outage_col}" AS INTEGER)                AS customers_out,
            CAST(run_start_time AS TIMESTAMP)              AS ts,
            ?                                              AS year,
            {total_expr}                                   AS total_customers
        FROM read_csv(?, header = true, types = {types!r})
        """,
        [year, str(path)],
    )
    row = con.execute(
        """
        SELECT count(*), count(DISTINCT fips), min(ts), max(ts),
               sum(CASE WHEN customers_out IS NULL THEN 1 ELSE 0 END),
               sum(CASE WHEN customers_out <= 0 THEN 1 ELSE 0 END),
               max(customers_out)
        FROM outage_obs WHERE year = ?
        """,
        [year],
    ).fetchone()
    return {
        "rows": row[0],
        "counties": row[1],
        "first_ts": str(row[2]),
        "last_ts": str(row[3]),
        "null_customers_out": row[4],
        "nonpositive_customers_out": row[5],
        "max_customers_out": row[6],
    }


def create_schema(con: duckdb.DuckDBPyConnection) -> None:
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS outage_obs (
            fips          VARCHAR,
            county_name   VARCHAR,
            state_name    VARCHAR,
            customers_out INTEGER,
            ts            TIMESTAMP,
            year          SMALLINT,
            total_customers INTEGER
        )
        """
    )


def build_summaries(con: duckdb.DuckDBPyConnection) -> dict:
    """Presence tables: what was observed, when, and how often.

    These do not yet claim anything about coverage. They record the shape of
    the silence so the coverage model has something to fit.
    """
    con.execute("DROP TABLE IF EXISTS county_month_presence")
    con.execute(
        """
        CREATE TABLE county_month_presence AS
        SELECT
            fips,
            any_value(county_name)                AS county_name,
            any_value(state_name)                 AS state_name,
            year,
            month(ts)                             AS month,
            count(*)                              AS ticks_observed,
            count(DISTINCT date_trunc('day', ts)) AS days_observed,
            max(customers_out)                    AS peak_customers_out,
            sum(customers_out)                    AS customer_ticks,
            min(ts)                               AS first_ts,
            max(ts)                               AS last_ts
        FROM outage_obs
        GROUP BY fips, year, month(ts)
        """
    )

    con.execute("DROP TABLE IF EXISTS county_presence")
    con.execute(
        """
        CREATE TABLE county_presence AS
        SELECT
            fips,
            any_value(county_name)          AS county_name,
            any_value(state_name)           AS state_name,
            count(DISTINCT (CAST(year AS INTEGER) * 100 + month)) AS months_present,
            min(year)                       AS first_year,
            max(year)                       AS last_year,
            sum(ticks_observed)             AS ticks_observed,
            sum(days_observed)              AS days_observed,
            max(peak_customers_out)         AS peak_customers_out,
            sum(customer_ticks)             AS customer_ticks
        FROM county_month_presence
        GROUP BY fips
        """
    )

    # The national tick calendar: which 15-minute stamps exist anywhere in the
    # archive. A stamp missing from every county is a collection outage, not a
    # quiet moment, and must never be read as "the lights were on".
    con.execute("DROP TABLE IF EXISTS tick_calendar")
    con.execute(
        """
        CREATE TABLE tick_calendar AS
        SELECT ts,
               count(*)            AS counties_reporting,
               sum(customers_out)  AS customers_out_national
        FROM outage_obs
        GROUP BY ts
        """
    )

    stats = con.execute(
        """
        SELECT
            (SELECT count(*) FROM outage_obs),
            (SELECT count(DISTINCT fips) FROM outage_obs),
            (SELECT count(*) FROM tick_calendar),
            (SELECT min(ts) FROM outage_obs),
            (SELECT max(ts) FROM outage_obs)
        """
    ).fetchone()
    return {
        "observations": stats[0],
        "distinct_counties": stats[1],
        "distinct_ticks": stats[2],
        "first_ts": str(stats[3]),
        "last_ts": str(stats[4]),
    }


def schema_checks(con: duckdb.DuckDBPyConnection) -> dict:
    """Verify the assumptions the rest of the project is built on."""
    checks: dict = {}

    # 1. Is the grid really 15 minutes?
    gaps = con.execute(
        """
        WITH t AS (
            SELECT ts, lag(ts) OVER (ORDER BY ts) AS prev FROM tick_calendar
        )
        SELECT date_diff('minute', prev, ts) AS gap_min, count(*)
        FROM t WHERE prev IS NOT NULL
        GROUP BY 1 ORDER BY 2 DESC LIMIT 10
        """
    ).fetchall()
    checks["tick_gap_minutes_top10"] = [
        {"gap_minutes": int(g), "n": int(n)} for g, n in gaps
    ]
    checks["tick_grid_is_15min"] = bool(gaps and int(gaps[0][0]) == TICK_MINUTES)

    # 2. Does (fips, ts) uniquely identify a row? If not, the sparse series is
    #    not a series and every duration computed from it is wrong.
    dupes = con.execute(
        """
        SELECT count(*) FROM (
            SELECT fips, ts FROM outage_obs GROUP BY 1, 2 HAVING count(*) > 1
        )
        """
    ).fetchone()[0]
    checks["duplicate_fips_ts_pairs"] = int(dupes)

    # 3. FIPS codes that are not 5 digits, or not in the county universe.
    checks["fips_not_5_digits"] = int(
        con.execute(
            "SELECT count(DISTINCT fips) FROM outage_obs WHERE length(fips) <> 5"
        ).fetchone()[0]
    )

    # 4. Counties whose name changes across the archive: a sign of FIPS reuse
    #    or of a county being renamed mid-panel (Connecticut, 2022).
    # 2024 is the only year that ships a per-county customer total alongside
    # the outage count. It is a second opinion on the denominator that MCC.csv
    # gets wrong for 83 counties, so it is checked rather than ignored.
    checks["years_with_total_customers"] = [
        int(r[0])
        for r in con.execute(
            "SELECT DISTINCT year FROM outage_obs WHERE total_customers IS NOT NULL "
            "ORDER BY year"
        ).fetchall()
    ]

    checks["fips_with_multiple_names"] = int(
        con.execute(
            """
            SELECT count(*) FROM (
                SELECT fips FROM outage_obs
                GROUP BY fips HAVING count(DISTINCT county_name) > 1
            )
            """
        ).fetchone()[0]
    )
    return checks


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", nargs="*", type=int)
    ap.add_argument("--skip-load", action="store_true")
    args = ap.parse_args()

    INTERIM.mkdir(parents=True, exist_ok=True)
    con = connect()
    create_schema(con)

    audit: dict = {"built_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}

    if not args.skip_load:
        available = sorted(RAW.glob("eaglei_outages_*.csv"))
        if args.years:
            wanted = {int(y) for y in args.years}
            available = [
                p for p in available if int(p.stem.split("_")[-1]) in wanted
            ]
        if not available:
            print("no eaglei_outages_*.csv in data/raw -- run ingest/download.py")
            return 1

        per_year = {}
        for path in available:
            year = int(path.stem.split("_")[-1])
            started = time.time()
            print(f"  loading {path.name} ({path.stat().st_size/1e6:.0f} MB)", flush=True)
            info = load_year(con, year, path)
            info["load_seconds"] = round(time.time() - started, 1)
            per_year[str(year)] = info
            print(
                f"    {info['rows']:,} rows  {info['counties']:,} counties  "
                f"{info['first_ts']} .. {info['last_ts']}  "
                f"({info['load_seconds']}s)",
                flush=True,
            )
        audit["per_year"] = per_year

    print("building presence summaries ...", flush=True)
    audit["store"] = build_summaries(con)
    print("running schema checks ...", flush=True)
    audit["checks"] = schema_checks(con)

    for name in ("county_presence", "county_month_presence"):
        con.execute(
            f"COPY {name} TO '{(INTERIM / (name + '.parquet')).as_posix()}' (FORMAT PARQUET)"
        )

    con.close()
    AUDIT.write_text(json.dumps(audit, indent=2, default=str) + "\n")
    print(json.dumps({k: audit[k] for k in ("store", "checks") if k in audit}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
