"""Rank possible study areas (step 2): one row per outfall, scored on size and pipe records.

    python src/shortlist.py

Traces the pipes upstream of every outfall through the city's node ids. The area served is an estimate from the
city's drainage sub-basins: each counts in proportion to how much of its main length belongs to the outfall.
Real sub-catchments come in step 6. Writes data/processed/outfall_candidates.csv and draws the finalists in
docs/figures/shortlist.png.
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

ROOT = Path(__file__).resolve().parent.parent
RAW, OUT = ROOT / "data" / "raw", ROOT / "data" / "processed" / "outfall_candidates.csv"
IN_SERVICE = 2  # lifecyclestatus; 4 matches the count of the city's abandoned mains
MIN_ACRES, MAX_ACRES = 320, 640  # 0.5 to 1 square mile
TRUNK = 18  # in
MAP = ROOT / "docs" / "figures" / "shortlist.png"
FINALISTS = {"19401STOF": "Sloan Lake", "17908STOF": "West Highland", "11968STOF": "Sunnyside"}


def load_mains() -> pd.DataFrame:
    m = gpd.read_file(RAW / "mains.gpkg")
    m = m[(m.lifecyclestatus == IN_SERVICE) & m.upstream_nodeid.notna() & m.downstream_nodeid.notna()].copy()
    m = m[m.upstream_nodeid != m.downstream_nodeid].reset_index(drop=True)
    m["length"] = m.length
    m["both_inverts"] = (m.upelev > 0) & (m.downelev > 0)
    m["complete"] = m.both_inverts & (m.height > 0)
    m["trunk"] = m.height >= TRUNK
    return m


def first_match(points: gpd.GeoDataFrame, areas: gpd.GeoDataFrame, column: str) -> pd.Series:
    """The named column of the area each point lies in; the first one where areas overlap."""
    joined = points.sjoin(areas, how="left")[column]
    return joined[~joined.index.duplicated()]


def upstream(target: str, into: dict[str, list[int]], up: np.ndarray) -> set[int]:
    """Row numbers of every pipe that can reach the target node."""
    pipes: set[int] = set()
    seen, stack = {target}, [target]
    while stack:
        for i in into.get(stack.pop(), ()):
            pipes.add(i)
            if up[i] not in seen:
                seen.add(up[i])
                stack.append(up[i])
    return pipes


def draw_finalists(m: gpd.GeoDataFrame, traced: dict[str, set[int]], flooding: gpd.GeoDataFrame) -> None:
    fig, axes = plt.subplots(1, 3, figsize=(10.5, 4.1), dpi=200)
    for ax, (end, name) in zip(axes, FINALISTS.items(), strict=True):
        p = m.loc[sorted(traced[end])]
        x0, y0, x1, y1 = p.total_bounds
        half = max(x1 - x0, y1 - y0) / 2 + 500
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        m.cx[cx - half : cx + half, cy - half : cy + half].plot(ax=ax, color="#d5d5d5", lw=0.5)
        p[~p.trunk].plot(ax=ax, color="#257de0", lw=0.5)
        p[p.trunk & p.complete].plot(ax=ax, color="#257de0", lw=1.7, label="18 in and larger, complete record")
        p[p.trunk & ~p.complete].plot(ax=ax, color="#c4472b", lw=2, label="18 in and larger, record has a gap")
        flooding.plot(
            ax=ax, color="#e8a33d", ec="#191919", lw=0.5, markersize=32, zorder=5, label="Known flooding spot"
        )
        out = p.geometry[p.downstream_nodeid == end].iloc[0].coords[-1]
        ax.plot(*out[:2], "^", color="#191919", ms=8, ls="", label="Outfall")
        ax.plot([cx - half + 300, cx - half + 1300], [cy - half + 300] * 2, color="#191919", lw=2)
        ax.text(cx - half + 800, cy - half + 420, "1,000 ft", fontsize=7, ha="center")
        ax.set(xlim=(cx - half, cx + half), ylim=(cy - half, cy + half), xticks=[], yticks=[], aspect="equal")
        ax.set(xlabel="", ylabel="")
        ax.set_title(name, fontsize=11, fontweight="bold")
        for side in ax.spines.values():
            side.set_color("#cccccc")
    fig.legend(*axes[0].get_legend_handles_labels(), loc="lower center", ncol=4, fontsize=8, frameon=False)
    fig.tight_layout(rect=(0, 0.06, 1, 1))
    MAP.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(MAP)
    plt.close(fig)


def main() -> None:
    m = load_mains()
    up, down = m.upstream_nodeid.to_numpy(), m.downstream_nodeid.to_numpy()
    into: dict[str, list[int]] = defaultdict(list)
    for i, d in enumerate(down):
        into[d].append(i)
    sources = set(up)
    ends = sorted({d for d in down if d.endswith("STOF")} - sources)
    traced = {e: upstream(e, into, up) for e in ends}

    # Each main goes to the sub-basin and neighborhood holding its midpoint.
    xy = {u: g.coords[0][:2] for u, g in zip(up, m.geometry, strict=True)}
    xy.update({d: g.coords[-1][:2] for d, g in zip(down, m.geometry, strict=True)})
    mid = m.set_geometry(m.geometry.interpolate(0.5, normalized=True))[["geometry"]]
    hoods = gpd.read_file(RAW / "neighborhoods.gpkg")[["NBHD_NAME", "geometry"]]
    basins = gpd.read_file(RAW / "subbasins.gpkg")[["AREA_AC", "IMPERVIOUS", "geometry"]].rename_axis("basin")
    m["hood"] = first_match(mid, hoods, "NBHD_NAME")
    m["basin"] = first_match(mid, basins.reset_index(), "basin")
    public = m[m.trunk | (m.ownedby == "DPUB")]
    basin_total = public.groupby("basin")["length"].sum()
    flooding = gpd.read_file(RAW / "flooding.gpkg")
    inlets = np.array(sorted(n for n in xy if n.endswith("STIL")))
    spots = np.c_[flooding.geometry.x, flooding.geometry.y]
    flood_inlet = inlets[cKDTree([xy[n] for n in inlets]).query(spots)[1]]

    rows = []
    for end, idx in traced.items():
        if len(idx) < 40:
            continue
        nodes = {n for i in idx for n in (up[i], down[i])}
        p = m.loc[sorted(idx)]
        mine = p[p.index.isin(public.index)].groupby("basin")["length"].sum()
        served = (mine / basin_total.loc[mine.index]) * basins.AREA_AC.loc[mine.index]
        acres = served.sum()
        if not MIN_ACRES <= acres <= MAX_ACRES:
            continue
        t = p[p.trunk]
        share = (p.groupby("hood")["length"].sum() / p["length"].sum()).sort_values(ascending=False)
        rows.append(
            {
                "outfall": end,
                "acres": round(acres),
                "neighborhoods": ", ".join(f"{n} {s:.0%}" for n, s in share.items() if s >= 0.08),
                "impervious_pct": round((served * basins.IMPERVIOUS.loc[mine.index]).sum() / acres),
                "pipes": len(p),
                "trunk_pipes": len(t),
                "trunk_miles": round(t.length.sum() / 5280, 1),
                "max_size_in": p.height.max(),
                "trunk_complete_pct": round(100 * t.loc[t.complete, "length"].sum() / t["length"].sum()),
                "all_complete_pct": round(100 * p.loc[p.complete, "length"].sum() / p["length"].sum()),
                "no_size": int((~(p.height > 0)).sum()),
                "adverse_trunk": int((t.both_inverts & (t.downelev > t.upelev)).sum()),
                "not_city_trunk_pct": round(100 * t.loc[t.ownedby != "DPUB", "length"].sum() / t["length"].sum()),
                # flow that can leave to another outfall, and open water entering the pipes from above
                "diversions": sum(1 for i in range(len(m)) if up[i] in nodes and i not in idx),
                "channel_inflows": sum(1 for n in nodes if n.endswith("STOF") and n != end),
                "flooding_spots": int(np.isin(flood_inlet, list(nodes)).sum()),
                "x": round(xy[end][0]),
                "y": round(xy[end][1]),
            }
        )
    table = pd.DataFrame(rows).sort_values("trunk_complete_pct", ascending=False)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    table.to_csv(OUT, index=False)
    draw_finalists(m, traced, flooding)
    print(f"{len(ends)} outfalls traced, {len(table)} serve {MIN_ACRES}-{MAX_ACRES} acres")
    with pd.option_context("display.width", 260, "display.max_columns", 30, "display.max_colwidth", 70):
        print(table.to_string(index=False))


if __name__ == "__main__":
    main()
