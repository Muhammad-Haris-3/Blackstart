"""Export the M0 coverage result for the front end.

Produces three files under web/public/data/, sized for a statically exported
Next.js app that ships them as plain assets and renders with D3 or Mapbox.

  coverage.json      the data, keyed by FIPS
  counties.topo.json county geometry as TopoJSON, quantised and simplified
  counties.geo.json  the same as GeoJSON, for Mapbox sources that want it

Three decisions worth stating, because they are what keep the payload small
and the map honest:

  Column-oriented, not row-oriented.  Each county is an array of values with a
  single shared `fields` header rather than an object with seven repeated key
  names. On 3,144 counties that is the difference between a file of about
  80 KB and one of about 300 KB before compression, for identical content.

  TopoJSON, not GeoJSON, as the default.  County borders are shared between
  neighbours; TopoJSON stores each border once instead of twice and quantises
  coordinates to an integer grid. The GeoJSON is emitted as well because some
  Mapbox setups want it, and it is roughly four times larger.

  Missing is null, never zero.  A county whose ownership mix could not be
  resolved is exported as null, not as 0.0. Zero means "no cooperatives here",
  and shading a county dark because its data is missing is the exact failure
  this project is about. The front end is expected to render nulls as absent.

    python analysis/export_site_data.py
    python analysis/export_site_data.py --simplify 0.005
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
INTERIM = ROOT / "data" / "interim"
GEO = ROOT / "data" / "raw" / "geo"
OUTDIR = ROOT / "web" / "public" / "data"

PANEL_MONTHS = 134

# Territories carry no defensible denominator and are excluded from the study;
# excluding them here too keeps the map and the analysis the same population.
EXCLUDE_STATE = {"72", "66", "60", "69", "78"}

# Connecticut's superseded county codes. The modern planning regions carry the
# reconciled coverage (see analysis/coverage.py), so shipping the old counties
# as well would draw the state twice.
CT_OLD = {f"090{n:02d}" for n in range(1, 16, 2)}

FIELDS = ["share", "months", "income", "noniou", "pop", "rucc", "st", "name"]


def load_counties() -> gpd.GeoDataFrame:
    frames = []
    for vintage in (2023, 2020):
        z = GEO / f"cb_{vintage}_us_county_500k.zip"
        if not z.exists():
            continue
        g = gpd.read_file(f"zip://{z.as_posix()}")
        geoid = next(c for c in g.columns if c.upper() == "GEOID")
        g = g.rename(columns={geoid: "fips"})[["fips", g.geometry.name]]
        if g.geometry.name != "geometry":
            g = g.rename_geometry("geometry")
        frames.append(g)
    # 2023 first, so Connecticut's planning regions win over the old counties.
    allg = pd.concat(frames, ignore_index=True).drop_duplicates("fips", keep="first")
    g = gpd.GeoDataFrame(allg, geometry="geometry", crs=frames[0].crs)
    g = g[~g["fips"].str[:2].isin(EXCLUDE_STATE)]
    return g[~g["fips"].isin(CT_OLD)]


def build_rows(panel: pd.DataFrame) -> tuple[dict, dict]:
    d = panel.copy()
    d["share"] = (d["months_present"] / PANEL_MONTHS).clip(0, 1)

    def num(v, nd=None):
        if v is None or (isinstance(v, float) and not np.isfinite(v)) or pd.isna(v):
            return None
        return round(float(v), nd) if nd is not None else int(v)

    rows: dict[str, list] = {}
    for r in d.itertuples(index=False):
        rows[r.fips] = [
            num(r.share, 4),
            num(r.months_present),
            num(r.median_hh_income),
            num(getattr(r, "noniou_share_of_utilities", None), 4),
            num(r.pop_2023),
            num(getattr(r, "rucc", None)),
            # The postal abbreviation, from SAIPE. Slicing the state *name* to
            # two letters is the obvious shortcut and it is wrong: it turns
            # Connecticut into CO, Alaska into AL and Kansas into KA.
            (str(r.state_abbr).strip().upper()
             if isinstance(getattr(r, "state_abbr", None), str) else None),
            str(r.county_name) if isinstance(r.county_name, str) else None,
        ]

    cuts = d["median_hh_income"].dropna().quantile([0.25, 0.5, 0.75]).round(0).tolist()
    obs = d[d["months_present"] > 0]
    meta = {
        "panel_months": PANEL_MONTHS,
        "panel_start": "2014-11-01",
        "panel_end": "2025-12-31",
        "counties": int(len(d)),
        "never_observed": int((d["months_present"] == 0).sum()),
        "under_75pct": int((d["share"] < 0.75).sum()),
        "population_under_75pct": int(d.loc[d["share"] < 0.75, "pop_2023"].fillna(0).sum()),
        "median_share": round(float(d["share"].median()), 4),
        "income_quartile_cuts": [int(c) for c in cuts],
        "counties_missing_ownership": int(
            d["noniou_share_of_utilities"].isna().sum()
        ),
        "note": (
            "share is the fraction of the 134-month EAGLE-I panel in which the "
            "county appears at all. Nulls mean the value could not be resolved "
            "and must not be rendered as zero."
        ),
        "sources": "ORNL EAGLE-I; EIA-861; US Census SAIPE/PEP; USDA ERS",
        "generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    meta["observed_counties"] = int(len(obs))
    return rows, meta


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--simplify", type=float, default=0.008,
                    help="douglas-peucker tolerance in degrees")
    ap.add_argument("--quantize", type=int, default=1e5.__int__())
    args = ap.parse_args()

    OUTDIR.mkdir(parents=True, exist_ok=True)
    panel = pd.read_parquet(INTERIM / "coverage_panel.parquet")
    rows, meta = build_rows(panel)

    payload = {"meta": meta, "fields": FIELDS, "counties": rows}
    data_path = OUTDIR / "coverage.json"
    data_path.write_text(json.dumps(payload, separators=(",", ":")))

    g = load_counties()
    g = g[g["fips"].isin(rows)].copy()
    # Simplify in a projected CRS so the tolerance means metres-ish rather than
    # degrees, then return to WGS84 for the web.
    g["geometry"] = (
        g.to_crs("EPSG:5070").geometry.simplify(args.simplify * 111_000).buffer(0)
    )
    g = g.set_geometry("geometry").set_crs("EPSG:5070").to_crs("EPSG:4326")

    geo_path = OUTDIR / "counties.geo.json"
    g[["fips", "geometry"]].to_file(geo_path, driver="GeoJSON")

    import topojson as tp

    topo = tp.Topology(g[["fips", "geometry"]], prequantize=args.quantize)
    topo_path = OUTDIR / "counties.topo.json"
    topo_path.write_text(topo.to_json())

    sizes = {
        p.name: round(p.stat().st_size / 1024, 1)
        for p in (data_path, geo_path, topo_path)
    }
    manifest = {
        "files": sizes,
        "meta": meta,
        "fields": FIELDS,
        "geometry_counties": int(len(g)),
    }
    (OUTDIR / "manifest.json").write_text(json.dumps(manifest, indent=2))

    print(json.dumps(meta, indent=2))
    print("\nfile sizes (KB):")
    for k, v in sizes.items():
        print(f"  {k:24} {v:>9,.1f}")
    print(f"\ngeometry features: {len(g):,}")
    print(f"exported -> {OUTDIR.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
