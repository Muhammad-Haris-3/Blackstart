"""Shared fixtures for the invariant suite.

The store is opened read-only and once per session. These tests run against
249 million rows, so every check is written as an aggregate that DuckDB can
answer from a single scan rather than as a fetch into pandas.
"""

from __future__ import annotations

import json
from pathlib import Path

import duckdb
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "blackstart.duckdb"
INTERIM = ROOT / "data" / "interim"
INGEST = ROOT / "ingest"
ANALYSIS = ROOT / "analysis"
WEB = ROOT / "web" / "public" / "data"


def _require(path: Path, how: str):
    if not path.exists():
        pytest.skip(f"{path.name} not built yet -- run {how}")
    return path


@pytest.fixture(scope="session")
def con():
    _require(DB, "ingest/build_store.py")
    c = duckdb.connect(str(DB), read_only=True)
    c.execute("PRAGMA threads=4")
    yield c
    c.close()


@pytest.fixture(scope="session")
def tables(con):
    return {
        r[0] for r in con.execute("SHOW TABLES").fetchall()
    }


def needs(tables: set[str], *names: str):
    missing = [n for n in names if n not in tables]
    if missing:
        pytest.skip(f"table(s) not built: {', '.join(missing)}")


@pytest.fixture(scope="session")
def store_audit():
    p = _require(INGEST / "store_audit.json", "ingest/build_store.py")
    return json.loads(p.read_text())


@pytest.fixture(scope="session")
def denominator():
    p = _require(INTERIM / "county_denominator.parquet", "ingest/denominator.py")
    return pd.read_parquet(p)


@pytest.fixture(scope="session")
def coverage_panel():
    p = _require(INTERIM / "coverage_panel.parquet", "analysis/coverage.py")
    return pd.read_parquet(p)


@pytest.fixture(scope="session")
def site_data():
    p = _require(WEB / "coverage.json", "analysis/export_site_data.py")
    return json.loads(p.read_text())
