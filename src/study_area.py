"""Cut the West Highland study area out of the citywide layers (step 2).

    python src/study_area.py

Traces the network of one outfall and keeps the pipes to model: city pipes of 18 inches and larger, and every
smaller city pipe between one of them and the outfall. Private systems with no city pipe above them are left
out; their runoff enters where they connect. Writes data/processed/west_highland.gpkg with the layers pipes
(as recorded, nothing fixed), all_pipes, nodes, leaving and boundary.
"""

from __future__ import annotations

from collections import defaultdict

import geopandas as gpd
import numpy as np
import pandas as pd

from shortlist import RAW, ROOT, first_match, load_mains, upstream

OUTFALL = "17908STOF"
AREA = ROOT / "data" / "processed" / "west_highland.gpkg"
FT_PER_MILE = 5280


def modelled(p: gpd.GeoDataFrame, into: dict[str, list[int]]) -> set[int]:
    """Row numbers of the pipes to model, out of the outfall's whole network p."""
    up, down = p.upstream_nodeid.to_dict(), p.downstream_nodeid.to_dict()
    city = set(p.index[p.ownedby != "PRIV"])

    def carries_city_water(i: int) -> bool:
        seen, stack = {i}, [i]
        while stack:
            j = stack.pop()
            if j in city:
                return True
            new = [k for k in into.get(up[j], ()) if k not in seen]
            seen.update(new)
            stack += new
        return False

    usable = {i for i in p.index if carries_city_water(i)}
    leaving: dict[str, list[int]] = defaultdict(list)
    for i in usable:
        leaving[up[i]].append(i)
    keep = {i for i in usable if p.trunk[i]}
    stack = list(keep)
    while stack:
        for j in leaving.get(down[stack.pop()], ()):
            if j not in keep:
                keep.add(j)
                stack.append(j)
    return keep


def main() -> None:
    m = load_mains()
    up, down = m.upstream_nodeid.to_numpy(), m.downstream_nodeid.to_numpy()
    into: dict[str, list[int]] = defaultdict(list)
    for i, d in enumerate(down):
        into[d].append(i)
    network = upstream(OUTFALL, into, up)
    all_pipes = m.loc[sorted(network)]
    pipes = m.loc[sorted(modelled(all_pipes, into))]

    ids = sorted(set(pipes.upstream_nodeid) | set(pipes.downstream_nodeid))
    xy = {u: g.coords[0][:2] for u, g in zip(pipes.upstream_nodeid, pipes.geometry, strict=True)}
    xy.update({d: g.coords[-1][:2] for d, g in zip(pipes.downstream_nodeid, pipes.geometry, strict=True)})
    manholes = gpd.read_file(RAW / "manholes.gpkg").drop_duplicates("assetid").set_index("assetid")
    fields = ["ground_elevation", "ground_elevation_source", "invert_1", "invert_2", "invert_3", "invert_4"]
    nodes = gpd.GeoDataFrame(
        manholes[fields].reindex(ids).rename_axis("node").reset_index(),
        geometry=gpd.points_from_xy(*np.array([xy[n] for n in ids]).T),
        crs=m.crs,
    )

    inside = set(all_pipes.upstream_nodeid) | set(all_pipes.downstream_nodeid)
    leaving = m[m.upstream_nodeid.isin(inside) & ~m.index.isin(network)]

    # First boundary: the city sub-basins whose mains mostly drain to this outfall. Refined in step 6.
    basins = gpd.read_file(RAW / "subbasins.gpkg").rename_axis("basin").reset_index()
    public = m[m.trunk | (m.ownedby == "DPUB")]
    mid = public.set_geometry(public.geometry.interpolate(0.5, normalized=True))[["geometry"]]
    basin = first_match(mid, basins[["basin", "geometry"]], "basin")
    share = pd.DataFrame({"basin": basin, "length": public["length"], "mine": public.index.isin(network)})
    share = share.assign(mine=share.length * share.mine).groupby("basin")[["length", "mine"]].sum()
    chosen = share.index[share.mine > 0.5 * share.length]
    boundary = basins[basins.basin.isin(chosen)][["SUBBASIN_ID", "AREA_AC", "IMPERVIOUS", "geometry"]]

    AREA.parent.mkdir(parents=True, exist_ok=True)
    AREA.unlink(missing_ok=True)
    for name, layer in dict(pipes=pipes, all_pipes=all_pipes, nodes=nodes, leaving=leaving, boundary=boundary).items():
        layer.to_file(AREA, layer=name, driver="GPKG")
    miles = pipes["length"].sum() / FT_PER_MILE
    print(f"{len(all_pipes)} pipes drain to {OUTFALL}; {len(pipes)} to model, {miles:.1f} miles")
    print(f"{len(nodes)} nodes; {len(leaving)} pipes lead out; boundary {boundary.area.sum() / 43560:.0f} acres")


if __name__ == "__main__":
    main()
