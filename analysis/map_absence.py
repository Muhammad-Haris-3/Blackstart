"""The absence, made visible.

A national map of how much of the twelve-year panel each county is observed
for. Counties never observed at all are drawn as holes rather than as a colour,
because that is what they are: not a low value, but no value.

This is the M0 result in one image. Coverage is graded almost entirely by who
owns the wires and not at all by how rich the county is, so the map should read
as a map of utility ownership -- rural cooperative and municipal territory
faint, investor-owned territory solid -- rather than as a map of poverty.

    python analysis/map_absence.py
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")

import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.patches import Patch

ROOT = Path(__file__).resolve().parents[1]
INTERIM = ROOT / "data" / "interim"
GEO = ROOT / "data" / "raw" / "geo"
DOCS = ROOT / "docs"

PANEL_MONTHS = 134
ALBERS = "EPSG:5070"          # CONUS Albers equal area
ALASKA = "EPSG:3338"

INK = "#111418"
PAPER = "#faf9f7"
HOLE = "#d94436"


# Connecticut's superseded county codes. The coverage panel carries the nine
# planning regions with reconciled months; the eight old counties appear in the
# 2020 boundary file and in no analysis output, so drawing them paints the whole
# state as never observed. This map did exactly that until it was caught on the
# social card -- the same bug already fixed in analysis/export_site_data.py.
CT_OLD = {f"090{n:02d}" for n in range(1, 16, 2)}


def load_geometry() -> gpd.GeoDataFrame:
    frames = []
    # 2023 first so Connecticut's planning regions win the deduplication.
    for vintage in (2023, 2020):
        z = GEO / f"cb_{vintage}_us_county_500k.zip"
        if not z.exists():
            continue
        g = gpd.read_file(f"zip://{z.as_posix()}")
        geoid = next(c for c in g.columns if c.upper() == "GEOID")
        g = g.rename(columns={geoid: "fips"})[["fips", g.geometry.name]]
        frames.append(g)
    allg = pd.concat(frames, ignore_index=True).drop_duplicates("fips", keep="first")
    allg = allg[~allg["fips"].isin(CT_OLD)]
    return gpd.GeoDataFrame(allg, geometry="geometry", crs=frames[0].crs)


def build() -> tuple[gpd.GeoDataFrame, dict]:
    panel = pd.read_parquet(INTERIM / "coverage_panel.parquet")
    panel["share"] = (panel["months_present"] / PANEL_MONTHS).clip(0, 1)
    geom = load_geometry()
    g = geom.merge(
        panel[["fips", "share", "months_present", "county_name", "state_name",
               "pop_2023", "noniou_share_of_utilities", "median_hh_income"]],
        on="fips", how="left",
    )
    stats = {
        "counties_with_geometry": int(len(g)),
        "counties_with_panel": int(g["share"].notna().sum()),
        "never_observed": int((g["months_present"] == 0).sum()),
        "under_75pct": int((g["share"] < 0.75).sum()),
        "population_under_75pct": int(
            g.loc[g["share"] < 0.75, "pop_2023"].fillna(0).sum()
        ),
    }
    return g, stats


def draw(g: gpd.GeoDataFrame, stats: dict, out: Path) -> None:
    conus = g[~g["fips"].str[:2].isin(["02", "15", "72", "66", "60", "69", "78"])]
    ak = g[g["fips"].str[:2] == "02"]

    conus = conus.to_crs(ALBERS)
    ak = ak.to_crs(ALASKA)

    # A single-hue ramp: the darker the county, the more of the panel it is
    # seen for. Deliberately not a diverging scale -- there is no midpoint here,
    # only more or less presence.
    cmap = LinearSegmentedColormap.from_list(
        "presence", ["#e8e4dd", "#a9bcc9", "#4a7189", "#1d3d51"]
    )

    fig = plt.figure(figsize=(15, 9.6), facecolor=PAPER)
    ax = fig.add_axes([0.02, 0.06, 0.96, 0.82])
    ax.set_facecolor(PAPER)

    observed = conus[conus["months_present"].fillna(0) > 0]
    missing = conus[conus["months_present"].fillna(0) == 0]

    observed.plot(
        ax=ax, column="share", cmap=cmap, vmin=0, vmax=1,
        linewidth=0.12, edgecolor="#ffffff",
    )
    # The holes. Drawn as hatched voids in the paper colour, outlined, so they
    # read as absence rather than as a dark value at the end of the ramp.
    if not missing.empty:
        missing.plot(
            ax=ax, facecolor=PAPER, edgecolor=HOLE, linewidth=0.9, hatch="////",
        )
    ax.set_axis_off()

    if not ak.empty:
        axk = fig.add_axes([0.02, 0.06, 0.20, 0.26])
        axk.set_facecolor(PAPER)
        ak_obs = ak[ak["months_present"].fillna(0) > 0]
        ak_miss = ak[ak["months_present"].fillna(0) == 0]
        ak_obs.plot(ax=axk, column="share", cmap=cmap, vmin=0, vmax=1,
                    linewidth=0.12, edgecolor="#ffffff")
        if not ak_miss.empty:
            ak_miss.plot(ax=axk, facecolor=PAPER, edgecolor=HOLE,
                         linewidth=0.7, hatch="////")
        axk.set_axis_off()
        axk.text(0.5, -0.04, "Alaska", transform=axk.transAxes, ha="center",
                 va="top", fontsize=10, color="#5b6570")

    fig.text(0.02, 0.955, "The counties America's outage record cannot see",
             fontsize=27, color=INK, fontweight="bold", va="top")
    fig.text(
        0.02, 0.905,
        "Share of the 134-month EAGLE-I panel (2014–2025) in which each county "
        "appears at all.\nThe archive is scraped from utility outage maps, so a "
        "utility that publishes nothing produces no outages.",
        fontsize=13, color="#4a5560", va="top", linespacing=1.5,
    )

    # Colour bar, drawn by hand so it can carry its own labels.
    cax = fig.add_axes([0.62, 0.135, 0.30, 0.018])
    grad = np.linspace(0, 1, 256).reshape(1, -1)
    cax.imshow(grad, aspect="auto", cmap=cmap, extent=(0, 1, 0, 1))
    cax.set_yticks([])
    cax.set_xticks([0, 0.25, 0.5, 0.75, 1.0])
    cax.set_xticklabels(["0%", "25%", "50%", "75%", "100%"], fontsize=9.5,
                        color="#4a5560")
    cax.tick_params(length=2, pad=2)
    for s in cax.spines.values():
        s.set_visible(False)
    cax.text(0, 1.9, "share of the panel a county is observed for",
             transform=cax.transAxes, fontsize=10, color="#4a5560")

    ax.legend(
        handles=[Patch(facecolor=PAPER, edgecolor=HOLE, hatch="////",
                       label="never observed, 2014–2025")],
        loc="lower left", bbox_to_anchor=(0.02, 0.02), frameon=False, fontsize=11,
    )

    fig.text(
        0.02, 0.045,
        f"{stats['never_observed']} counties never appear in twelve years. "
        f"{stats['under_75pct']} counties, home to "
        f"{stats['population_under_75pct']/1e6:.1f} million people, appear in "
        f"under three quarters of the panel.",
        fontsize=12.5, color=INK, va="top",
    )
    fig.text(
        0.02, 0.018,
        "Coverage is graded by utility ownership, not income: a county served "
        "entirely by cooperatives and municipals appears at 6% the odds of a "
        "comparable investor-owned county.\n"
        "Source: ORNL EAGLE-I · EIA-861 · US Census. Blackstart, M0.",
        fontsize=9.5, color="#6b7580", va="top", linespacing=1.6,
    )

    DOCS.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=170, facecolor=PAPER)
    plt.close(fig)


def draw_og(g: "gpd.GeoDataFrame", stats: dict, out: Path) -> None:
    """A 1200x630 social card.

    Same data, different job: this one is read at thumbnail size in a feed, so
    it carries CONUS only, a single sentence, and no legend. An Alaska inset and
    a colour bar are illegible at 400px wide and would only add noise.
    """
    conus = g[~g["fips"].str[:2].isin(["02", "15", "72", "66", "60", "69", "78"])]
    conus = conus.to_crs(ALBERS)
    cmap = LinearSegmentedColormap.from_list(
        "presence", ["#e8e4dd", "#a9bcc9", "#4a7189", "#1d3d51"]
    )

    fig = plt.figure(figsize=(12, 6.3), dpi=100, facecolor=PAPER)
    ax = fig.add_axes([0.0, -0.06, 1.0, 0.88])
    ax.set_facecolor(PAPER)

    observed = conus[conus["months_present"].fillna(0) > 0]
    missing = conus[conus["months_present"].fillna(0) == 0]
    observed.plot(ax=ax, column="share", cmap=cmap, vmin=0, vmax=1,
                  linewidth=0.1, edgecolor="#ffffff")
    if not missing.empty:
        missing.plot(ax=ax, facecolor=PAPER, edgecolor=HOLE, linewidth=1.0,
                     hatch="////")
    ax.set_axis_off()

    # 26pt, not 30: at 30 the headline overruns 1200px and the last word is
    # clipped off the card, which is only visible once you look at the render.
    fig.text(0.045, 0.945, "The counties America's outage record cannot see",
             fontsize=26, color=INK, fontweight="bold", va="top")
    fig.text(0.045, 0.865,
             f"{stats['never_observed']} counties never appear in twelve years. "
             f"Coverage is graded by utility ownership, not income.",
             fontsize=15, color="#4a5560", va="top")
    fig.text(0.045, 0.035, "Blackstart  ·  ORNL EAGLE-I · EIA-861 · US Census",
             fontsize=11.5, color="#6b7580", va="bottom")

    fig.savefig(out, dpi=100, facecolor=PAPER)
    plt.close(fig)


def main() -> int:
    g, stats = build()
    out = DOCS / "coverage_absence_map.png"
    draw(g, stats, out)
    (DOCS / "coverage_absence_map.json").write_text(
        json.dumps(stats, indent=2) + "\n"
    )
    print(json.dumps(stats, indent=2))
    print(f"\nmap -> {out.relative_to(ROOT)}  ({out.stat().st_size/1e6:.1f} MB)")

    og = ROOT / "web" / "public" / "og.png"
    if og.parent.exists():
        draw_og(g, stats, og)
        print(f"og card -> {og.relative_to(ROOT)}  ({og.stat().st_size/1e3:.0f} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
