"""Invariants the whole project rests on.

Every assertion here corresponds to something in FINDINGS.md that was found
the hard way. The point is not coverage for its own sake -- it is that a
finding which cost an afternoon to discover should cost one second to
re-check, and should fail loudly if a re-run of the pipeline reintroduces it.

Each test names the finding it locks down.

    python -m pytest tests -q
"""

from __future__ import annotations

import datetime as dt

import pytest

from conftest import needs

TICK_MINUTES = 15
GRID_HOURS = 0.25

# FINDINGS section 7: EAGLE-I reports Connecticut under both the old counties
# and the new planning regions between these instants.
CT_OVERLAP_START = "2025-05-29 00:00:00"
CT_OVERLAP_END = "2025-06-03 00:00:00"

TERRITORIES = ("72", "66", "60", "69", "78")


# --------------------------------------------------------------- the raw store

def test_fips_timestamp_pairs_are_unique(con, tables):
    """A sparse series is only a series if each county has one row per tick."""
    needs(tables, "outage_obs")
    dupes = con.execute(
        "SELECT count(*) FROM (SELECT fips, ts FROM outage_obs "
        "GROUP BY 1, 2 HAVING count(*) > 1)"
    ).fetchone()[0]
    assert dupes == 0, f"{dupes} duplicate (fips, ts) pairs"


def test_every_fips_is_five_digits(con, tables):
    """Reading fips_code as an integer destroys every county code below 10000.

    That is the single most common way this dataset is corrupted, so it is
    asserted rather than assumed.
    """
    needs(tables, "outage_obs")
    bad = con.execute(
        "SELECT count(DISTINCT fips) FROM outage_obs WHERE length(fips) <> 5"
    ).fetchone()[0]
    assert bad == 0


def test_customers_out_is_never_negative(con, tables):
    needs(tables, "outage_obs")
    neg = con.execute(
        "SELECT count(*) FROM outage_obs WHERE customers_out < 0"
    ).fetchone()[0]
    assert neg == 0


def test_the_grid_is_fifteen_minutes(con, tables):
    """FINDINGS 1: the interval every duration in this project is counted in."""
    needs(tables, "tick_calendar")
    modal_gap, n = con.execute(
        """
        WITH t AS (SELECT ts, lag(ts) OVER (ORDER BY ts) AS prev FROM tick_calendar)
        SELECT date_diff('minute', prev, ts) AS gap, count(*) AS n
        FROM t WHERE prev IS NOT NULL
        GROUP BY 1 ORDER BY n DESC LIMIT 1
        """
    ).fetchone()
    assert modal_gap == TICK_MINUTES
    total = con.execute("SELECT count(*) - 1 FROM tick_calendar").fetchone()[0]
    assert n / total > 0.99, "under 99% of tick transitions are 15 minutes"


def test_all_twelve_archive_years_are_loaded(con, tables, store_audit):
    """The 2023 file renames the outage column to `sum` and 2024 adds a sixth.

    A forgiving reader produces a year of nulls and carries on, which is how a
    whole year silently goes missing (FINDINGS 12).
    """
    needs(tables, "outage_obs")
    years = {
        int(r[0])
        for r in con.execute("SELECT DISTINCT year FROM outage_obs").fetchall()
    }
    assert years == set(range(2014, 2026)), f"missing years: {set(range(2014,2026)) - years}"
    for y in (2023, 2024):
        n = con.execute(
            "SELECT count(*) FROM outage_obs WHERE year = ?", [y]
        ).fetchone()[0]
        assert n > 10_000_000, f"{y} loaded only {n:,} rows"


def test_2024_is_the_only_year_with_total_customers(con, tables):
    needs(tables, "outage_obs")
    years = {
        int(r[0])
        for r in con.execute(
            "SELECT DISTINCT year FROM outage_obs WHERE total_customers IS NOT NULL"
        ).fetchall()
    }
    assert years == {2024}, f"unexpected years carrying total_customers: {years}"


# ------------------------------------------------------------------- geography

def test_connecticut_reports_under_both_geographies_in_the_overlap(con, tables):
    """FINDINGS 7: on 2025-05-29 both CT geographies are live at once.

    This asserts the defect still exists in the *raw* data, because the
    exclusion downstream is only justified while it does. If ORNL reissues the
    archive with the overlap removed, this test should fail and the exclusion
    should be revisited rather than left in place forever.
    """
    needs(tables, "outage_obs")
    old, new = con.execute(
        f"""
        SELECT
          count(*) FILTER (WHERE fips < '09100'),
          count(*) FILTER (WHERE fips >= '09100')
        FROM outage_obs
        WHERE fips LIKE '09%'
          AND ts >= TIMESTAMP '{CT_OVERLAP_START}'
          AND ts <  TIMESTAMP '{CT_OVERLAP_END}'
        """
    ).fetchone()
    assert old > 0 and new > 0, "the CT overlap is no longer present in the raw data"


def test_no_eligible_event_falls_in_the_ct_overlap(con, tables):
    """The registered exclusion is actually applied."""
    needs(tables, "event_eligibility")
    leaked = con.execute(
        f"""
        SELECT count(*) FROM event_eligibility
        WHERE eligible
          AND substr(fips, 1, 2) = '09'
          AND start_ts >= TIMESTAMP '{CT_OVERLAP_START}'
          AND start_ts <  TIMESTAMP '{CT_OVERLAP_END}'
        """
    ).fetchone()[0]
    assert leaked == 0, f"{leaked} eligible events inside the CT double-count window"


def test_connecticut_coverage_is_reconciled_not_naive(coverage_panel):
    """FINDINGS 7 again, from the other direction.

    Connecticut's planning regions carry 8 months of the panel if the old
    county codes are ignored, and about 133 if they are credited. A naive FIPS
    join produces the first number and no error.
    """
    ct = coverage_panel[coverage_panel["fips"].str.startswith("091")]
    assert len(ct) == 9, "expected nine Connecticut planning regions"
    assert ct["months_present"].min() > 100, (
        f"CT planning regions carry only {ct['months_present'].min()} months -- "
        "the superseded-geography reconciliation is not being applied"
    )


def test_superseded_alaska_areas_are_credited(coverage_panel):
    """Valdez-Cordova's presence has to reach Chugach and Copper River."""
    ak = coverage_panel.set_index("fips")
    for fips in ("02063", "02066"):
        if fips in ak.index:
            assert ak.at[fips, "months_present"] > 0, (
                f"{fips} shows no months; the Alaska crosswalk is not applied"
            )


# ----------------------------------------------------------------- denominator

def test_denominator_exists_for_every_county(denominator):
    assert denominator["customers"].notna().all()
    assert (denominator["customers"] > 0).all()


def test_every_denominator_records_its_source(denominator):
    """A result must be traceable to the rule that produced its denominator."""
    assert denominator["customers_source"].notna().all()
    assert set(denominator["customers_source"]) <= {
        "mcc", "eia_allocated", "population_scaled"
    }


def test_broken_mcc_counties_do_not_use_mcc(denominator):
    """FINDINGS 4: MCC.csv lists Durham County, NC with 6,008 customers.

    Any county outside the plausible band must have been repaired, not passed
    through.
    """
    d = denominator[denominator["pop_2023"] > 0].copy()
    d["ratio"] = d["eaglei_customers"] / d["pop_2023"]
    implausible = d[
        d["eaglei_customers"].notna()
        & (~d["ratio"].between(0.15, 1.20))
    ]
    leaked = implausible[implausible["customers_source"] == "mcc"]
    assert leaked.empty, (
        f"{len(leaked)} counties with an implausible MCC value still use it: "
        f"{leaked['fips'].head(5).tolist()}"
    )


def test_repaired_denominators_are_plausible(denominator):
    """The repair has to land in the band it was built to restore."""
    d = denominator[
        (denominator["customers_source"] != "mcc") & (denominator["pop_2023"] > 100)
    ].copy()
    if d.empty:
        pytest.skip("no repaired counties")
    d["ratio"] = d["customers"] / d["pop_2023"]
    bad = d[~d["ratio"].between(0.05, 2.0)]
    assert bad.empty, f"{len(bad)} repaired denominators are still implausible"


# ---------------------------------------------------------------------- events

def test_durations_lie_on_the_fifteen_minute_grid(con, tables):
    """Nothing is known more precisely than a tick (Amendment 2)."""
    needs(tables, "outage_events")
    off = con.execute(
        f"""
        SELECT count(*) FROM outage_events
        WHERE abs(restore_hours_from_peak / {GRID_HOURS}
                  - round(restore_hours_from_peak / {GRID_HOURS})) > 1e-9
        """
    ).fetchone()[0]
    assert off == 0, f"{off} events have a duration off the 15-minute grid"


def test_restoration_time_is_never_negative(con, tables):
    needs(tables, "outage_events")
    neg = con.execute(
        "SELECT count(*) FROM outage_events WHERE restore_hours_from_peak < 0"
    ).fetchone()[0]
    assert neg == 0


def test_peak_lies_inside_the_event(con, tables):
    needs(tables, "outage_events")
    bad = con.execute(
        "SELECT count(*) FROM outage_events "
        "WHERE peak_tick < start_tick OR peak_tick > end_tick"
    ).fetchone()[0]
    assert bad == 0


def test_eligible_events_exclude_territories_and_2014(con, tables):
    needs(tables, "event_eligibility")
    bad_terr = con.execute(
        f"SELECT count(*) FROM event_eligibility WHERE eligible "
        f"AND substr(fips, 1, 2) IN {TERRITORIES}"
    ).fetchone()[0]
    assert bad_terr == 0, f"{bad_terr} eligible events in excluded territories"

    bad_year = con.execute(
        "SELECT count(*) FROM event_eligibility WHERE eligible AND year < 2015"
    ).fetchone()[0]
    assert bad_year == 0, f"{bad_year} eligible events before 2015"


def test_censored_events_are_flagged_not_dropped(con, tables):
    """A censored event is an observation, not a short outage.

    If the censored count ever reaches zero, something is silently discarding
    them rather than carrying them into the model.
    """
    needs(tables, "event_eligibility")
    n = con.execute(
        "SELECT count(*) FROM event_eligibility WHERE eligible AND right_censored"
    ).fetchone()[0]
    assert n > 0, "no right-censored events survive into the eligible set"


# ------------------------------------------------------------------ storm join

def test_matched_events_lie_inside_their_episode_window(con, tables):
    """The registered window is -6h to +24h around the episode (section 4)."""
    needs(tables, "storm_matched")
    outside = con.execute(
        """
        SELECT count(*) FROM storm_matched
        WHERE peak_ts < ep_begin - INTERVAL 6 HOUR
           OR peak_ts > ep_end   + INTERVAL 24 HOUR
        """
    ).fetchone()[0]
    assert outside == 0, f"{outside} matched events fall outside the registered window"


def test_each_event_matches_exactly_one_episode(con, tables):
    """Ties are broken by nearest window centre; none may survive unbroken."""
    needs(tables, "storm_matched")
    dupes = con.execute(
        "SELECT count(*) FROM (SELECT fips, event_seq FROM storm_matched "
        "GROUP BY 1, 2 HAVING count(*) > 1)"
    ).fetchone()[0]
    assert dupes == 0, f"{dupes} events matched to more than one episode"


def test_zone_expansion_produces_no_duplicate_event_counties(con, tables):
    needs(tables, "storm_event_county")
    dupes = con.execute(
        "SELECT count(*) FROM (SELECT event_id, fips FROM storm_event_county "
        "GROUP BY 1, 2 HAVING count(*) > 1)"
    ).fetchone()[0]
    assert dupes == 0


# ------------------------------------------------------------------ site export

def test_exported_rows_match_the_field_header(site_data):
    n = len(site_data["fields"])
    bad = [k for k, v in site_data["counties"].items() if len(v) != n]
    assert not bad, f"{len(bad)} exported counties have the wrong number of fields"


def test_missing_ownership_exports_as_null_not_zero(site_data):
    """Shading a county dark because its data is missing is the exact failure
    this project is about."""
    idx = site_data["fields"].index("noniou")
    nulls = sum(1 for v in site_data["counties"].values() if v[idx] is None)
    assert nulls == site_data["meta"]["counties_missing_ownership"]
    assert nulls > 0, "expected some counties to have unresolved ownership"


def test_exported_state_codes_are_real_postal_abbreviations(site_data):
    """Slicing the state name to two letters turns Connecticut into CO."""
    valid = {
        "AL","AK","AZ","AR","CA","CO","CT","DE","DC","FL","GA","HI","ID","IL",
        "IN","IA","KS","KY","LA","ME","MD","MA","MI","MN","MS","MO","MT","NE",
        "NV","NH","NJ","NM","NY","NC","ND","OH","OK","OR","PA","RI","SC","SD",
        "TN","TX","UT","VT","VA","WA","WV","WI","WY",
    }
    idx = site_data["fields"].index("st")
    bad = {v[idx] for v in site_data["counties"].values() if v[idx] not in valid}
    bad.discard(None)
    assert not bad, f"invalid state codes exported: {sorted(bad)[:10]}"


def test_export_excludes_the_superseded_ct_counties(site_data):
    """Shipping both geographies would draw Connecticut twice."""
    old = {f"090{n:02d}" for n in range(1, 16, 2)}
    leaked = old & set(site_data["counties"])
    assert not leaked, f"superseded CT counties in the export: {sorted(leaked)}"


def test_exported_shares_are_bounded(site_data):
    idx = site_data["fields"].index("share")
    vals = [v[idx] for v in site_data["counties"].values() if v[idx] is not None]
    assert vals, "no shares exported"
    assert min(vals) >= 0.0 and max(vals) <= 1.0


def test_storm_type_does_not_change_between_runs(con, tables):
    """Amendment 10: mode() broke ties at random, flipping is_convective for
    up to 1,643 matched events between identical runs."""
    if "storm_episode_extent" not in tables:
        pytest.skip("storm join not built")
    q = "SELECT episode_id, modal_event_type FROM storm_episode_extent ORDER BY 1"
    first = con.execute(q).fetchall()
    ties = con.execute(
        """
        WITH k AS (SELECT episode_id, event_type, count(*) n FROM storm_events
                   WHERE episode_id IS NOT NULL
                     AND begin_utc_std IS NOT NULL AND end_utc_std IS NOT NULL
                   GROUP BY ALL),
             top AS (SELECT episode_id, max(n) n FROM k GROUP BY 1)
        SELECT k.episode_id, min(k.event_type)
        FROM k JOIN top USING (episode_id, n) GROUP BY 1 ORDER BY 1
        """
    ).fetchall()
    assert first == ties
