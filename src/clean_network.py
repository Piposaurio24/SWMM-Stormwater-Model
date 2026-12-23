"""Turn the city's record into a connected network ready for SWMM (step 4).

    python src/clean_network.py

Applies data/proposed_fixes.csv, snaps the pipe ends to their nodes, gives every pipe a SWMM shape and a
roughness and every node a ground and bottom elevation, then checks the result and stops if it isn't sound.
Writes data/processed/clean_network.gpkg (layers pipes and nodes) and data/processed/fix_log.csv, which lists
every value that is not the city's own.
"""

from __future__ import annotations

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
import shapely

from network_checks import FIXES, apply_fixes, load_ground, load_pipes, problems
from shortlist import RAW, ROOT
from study_area import AREA, OUTFALL

CLEAN = ROOT / "data" / "processed" / "clean_network.gpkg"
LOG = ROOT / "data" / "processed" / "fix_log.csv"
FT = 0.3048006096  # metres in a US survey foot
SHAPES = {"C": "CIRCULAR", "R": "RECT_CLOSED", "O": "HORIZ_ELLIPSE"}
# Middle of the range in table A.7 of the SWMM 5.2 user's manual (ASCE 1982)
ROUGHNESS = {"RCP": 0.013, "CP": 0.013, "VCP": 0.013, "PVC": 0.013, "BR": 0.015}
SNAP_LIMIT = 1.0  # ft


def sample_lidar(points: gpd.GeoSeries) -> pd.Series:
    """Ground elevation (ft) of the 1 m terrain at each point."""
    with rasterio.open(RAW / "dem_1m.tif") as dem:
        at = points.to_crs(dem.crs)
        z = np.array([v[0] for v in dem.sample(zip(at.x, at.y, strict=True))], dtype=float)
        if dem.nodata is not None:
            z[z == dem.nodata] = np.nan
    return pd.Series(z / FT, index=points.index)


def snap(line: shapely.LineString, start: shapely.Point, end: shapely.Point) -> shapely.LineString:
    return shapely.LineString([(start.x, start.y), *[c[:2] for c in line.coords[1:-1]], (end.x, end.y)])


def clean(
    recorded: gpd.GeoDataFrame, points: gpd.GeoSeries, ground: pd.Series, lidar: pd.Series, fixes: pd.DataFrame
) -> tuple[gpd.GeoDataFrame, gpd.GeoDataFrame, pd.DataFrame]:
    """The clean pipes, the clean nodes and the log of every value that isn't the city's own."""
    p, ground = apply_fixes(recorded, ground, fixes)
    log = [fixes[["record", "field", "recorded", "proposed", "rule", "confidence", "reason"]]]

    def note(records, field, was, now, rule, confidence, reason):
        columns = dict(record=records, field=field, recorded=was, proposed=now)
        log.append(pd.DataFrame(columns).assign(rule=rule, confidence=confidence, reason=reason))

    no_ground = ground.index[ground.isna()]
    ground = ground.fillna(lidar)
    note(no_ground, "ground_elevation", np.nan, ground[no_ground].round(2).to_numpy(), "lidar", "medium",
         "No ground elevation recorded")  # fmt: skip
    odd = p.index[~p.pipeshape.isin(SHAPES)]
    note(
        odd,
        "pipeshape",
        p.pipeshape[odd].to_numpy(),
        "C",
        "assumed",
        "medium",
        "Shape unknown; round like its neighbors",
    )
    bare = p.index[~p.material.isin(ROUGHNESS)]
    note(
        bare,
        "roughness",
        p.material[bare].to_numpy(),
        0.013,
        "assumed",
        "medium",
        "Material unknown; value for clay or concrete",
    )

    starts, ends = points[p.upstream_nodeid], points[p.downstream_nodeid]
    moved = [
        max(shapely.Point(g.coords[0][:2]).distance(a), shapely.Point(g.coords[-1][:2]).distance(b))
        for g, a, b in zip(p.geometry, starts, ends, strict=True)
    ]
    if max(moved) > SNAP_LIMIT:
        raise ValueError(f"{p.index[int(np.argmax(moved))]} ends {max(moved):.1f} ft from its node")

    changed = fixes.groupby("record").field.agg(" ".join)
    pipes = gpd.GeoDataFrame(
        {
            "from_node": p.upstream_nodeid,
            "to_node": p.downstream_nodeid,
            "up_invert": p.upelev,
            "down_invert": p.downelev,
            "length_ft": p["length"].round(2),
            "slope": (p.upelev - p.downelev) / p["length"],
            "shape": p.pipeshape.map(SHAPES).fillna("CIRCULAR"),
            "height_ft": p.height / 12,
            "width_ft": p.width / 12,
            "material": p.material,
            "roughness": p.material.map(ROUGHNESS).fillna(0.013),
            "changed": changed.reindex(p.index).fillna(""),
        },
        geometry=[snap(g, a, b) for g, a, b in zip(p.geometry, starts, ends, strict=True)],
        crs=p.crs,
    ).rename_axis("pipe")

    ends_at = pd.concat([pipes.set_index("from_node").up_invert, pipes.set_index("to_node").down_invert])
    nodes = gpd.GeoDataFrame({"ground": ground.round(2)}, geometry=points, crs=points.crs)
    nodes["ground_source"] = np.where(nodes.index.isin(no_ground), "lidar", "city")
    nodes.loc[fixes.record[fixes.field == "ground_elevation"], "ground_source"] = "lidar"
    nodes["invert"] = ends_at.groupby(level=0).min()
    nodes["depth"] = (nodes.ground - nodes.invert).round(2)
    nodes.loc[OUTFALL, "depth"] = np.nan  # open to the river, not a manhole
    nodes["type"] = np.where(nodes.index == OUTFALL, "outfall", "junction")
    return pipes, nodes.rename_axis("node"), pd.concat(log, ignore_index=True)


def faults(pipes: gpd.GeoDataFrame, nodes: gpd.GeoDataFrame) -> list[str]:
    """What would stop water from flowing through the network; empty when it is sound."""
    found = []
    numbers = ["up_invert", "down_invert", "length_ft", "height_ft", "width_ft", "roughness"]
    if pipes[numbers].isna().any(axis=None) or nodes[["ground", "invert"]].isna().any(axis=None):
        found.append("missing values")
    if (pipes.slope <= 0).any():
        found.append(f"flat or uphill: {pipes.index[pipes.slope <= 0].tolist()}")
    crown = pd.concat(
        [
            pd.Series((pipes.up_invert + pipes.height_ft).to_numpy(), index=pipes.from_node),
            pd.Series((pipes.down_invert + pipes.height_ft).to_numpy(), index=pipes.to_node),
        ]
    )
    buried = nodes.ground.reindex(crown.index) - crown
    if (buried.drop(OUTFALL, errors="ignore") < 0).any():
        found.append(f"above the ground at {sorted(set(buried.index[buried < 0]))}")
    into = pipes.groupby("to_node").from_node.agg(list).to_dict()
    reached, stack = {OUTFALL}, [OUTFALL]
    while stack:
        for n in into.get(stack.pop(), ()):
            if n not in reached:
                reached.add(n)
                stack.append(n)
    if lost := set(nodes.index) - reached:
        found.append(f"cannot reach the outfall: {sorted(lost)}")
    if (pipes.from_node == OUTFALL).any():
        found.append("a pipe leaves the outfall")
    return found


def main() -> None:
    recorded, ground, fixes = load_pipes(), load_ground(), pd.read_csv(FIXES)
    points = gpd.read_file(AREA, layer="nodes").set_index("node").geometry
    lidar = sample_lidar(points)
    pipes, nodes, log = clean(recorded, points, ground, lidar, fixes)
    if found := faults(pipes, nodes):
        raise SystemExit("Not sound: " + "; ".join(found))

    CLEAN.unlink(missing_ok=True)
    pipes.reset_index().to_file(CLEAN, layer="pipes", driver="GPKG")
    nodes.reset_index().to_file(CLEAN, layer="nodes", driver="GPKG")
    log.to_csv(LOG, index=False, lineterminator="\n")
    print(f"{len(pipes)} pipes, {len(nodes)} nodes, one outfall; every node drains to it")
    print(f"{len(log)} values are not the city's own ({len(fixes)} fixes); steepest {pipes.slope.max():.1%}, "
          f"flattest {pipes.slope.min():.2%}")  # fmt: skip
    steps = problems(*apply_fixes(recorded, ground, fixes))["manholes with the way out higher than the way in"]
    print(f"{len(steps)} manholes still hold standing water: {', '.join(steps)}")
    differs = (nodes.ground - lidar).abs()
    print(f"ground more than 3 ft from the lidar: {differs[differs > 3].round(1).to_dict()}")


if __name__ == "__main__":
    main()
