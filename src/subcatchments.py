"""Divide the ground into sub-catchments and measure them (step 6).

    python src/subcatchments.py

Every 1 m cell of the terrain goes to the inlet its water reaches first, filling hollows on the way. Each inlet is
followed through the pipes, small ones and side taps included, to the outfall. Inlets are then grouped along the
pipes into sub-catchments of at least MIN_ACRES. Each sub-catchment's flow is shared among the modelled nodes that
receive it, in proportion to the area behind each.

Writes data/processed/subcatchments.gpkg (layers subcatchments and inlets), data/processed/loads.csv (the shares) and
docs/figures/subcatchments.png.
"""

from __future__ import annotations

import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import rasterio
import shapely
from rasterio.features import rasterize, shapes
from scipy.ndimage import find_objects
from skimage.graph import MCP
from skimage.segmentation import watershed

from build_model import load
from shortlist import IN_SERVICE, RAW, ROOT, load_mains
from study_area import AREA, OUTFALL

SUBCATCHMENTS = ROOT / "data" / "processed" / "subcatchments.gpkg"
LOADS = ROOT / "data" / "processed" / "loads.csv"
MAP = ROOT / "docs" / "figures" / "subcatchments.png"
MIN_ACRES = 5.0
TOUCHING = 1.5  # ft; a side pipe ending this close to another pipe drains into it
RIVER_BANK = 10.0  # ft; a drain ending within this height of our outfall is taken to reach the river
INLET_RADIUS = 1.5  # m, to catch the gutter beside the inlet
ACRE = 4046.8564224  # square metres
FT = 0.3048006096  # metres in a US survey foot
COMMERCIAL = ["Commercial/Retail", "Office", "Mixed-use", "Entertainment/Cultural", "Parking", "Industrial"]


class Pipes:
    """All pipes in service, to follow water through them."""

    def __init__(self, mains: gpd.GeoDataFrame, network: set[str]):
        self.up, self.down = mains.upstream_nodeid.to_numpy(), mains.downstream_nodeid.to_numpy()
        self.lines, self.network = mains.geometry.to_numpy(), network
        self.tree = shapely.STRtree(self.lines)
        self.onward = dict(zip(self.up, self.down, strict=True))
        self.end = {d: shapely.Point(g.coords[-1][:2]) for d, g in zip(self.down, self.lines, strict=True)}

    def follow(self, node: str, point: shapely.Point) -> tuple[str, str]:
        """Where an inlet's water goes: ("ours", first node of our network), ("other", outfall) or ("unknown", end)."""
        seen: set[str] = set()
        while True:
            if node in self.network:
                return "ours", node
            if node.endswith("STOF"):
                return "other", node
            if node in seen:
                return "unknown", node
            seen.add(node)
            if node in self.onward:
                node = self.onward[node]
                point = self.end[node]
                continue
            near = [k for k in self.tree.query(point.buffer(TOUCHING)) if self.lines[k].distance(point) < TOUCHING]
            near = [k for k in near if self.down[k] not in seen]
            if not near:
                return "unknown", node
            k = min(near, key=lambda k: (self.down[k] not in self.network, self.lines[k].distance(point)))
            # Into our own pipe: count it from the pipe's upper end, so that pipe carries it
            node = self.up[k] if self.up[k] in self.network else self.down[k]
            point = shapely.Point(self.lines[k].coords[-1][:2])


def group(acres: pd.Series, onward: dict[str, str], minimum: float = MIN_ACRES) -> pd.Series:
    """The node at which the area entering each node is cut off as a sub-catchment.

    Works down the pipes, adding up area until there is enough; what is left at the outfall joins the last one cut.
    """

    def steps_to_go(n: str) -> int:
        k = 0
        while n in onward:
            n, k = onward[n], k + 1
        return k

    held: dict[str, list[str]] = {n: [n] for n in acres.index}
    cut: dict[str, str] = {}
    every = set(acres.index)
    for n in acres.index:
        while n in onward:
            n = onward[n]
            every.add(n)
    for n in sorted(every, key=lambda n: (-steps_to_go(n), n)):
        members = held.pop(n, [])
        if not members:
            continue
        if acres[members].sum() >= minimum:
            cut.update(dict.fromkeys(members, n))
        elif n in onward:
            held.setdefault(onward[n], []).extend(members)
        else:
            last = min((c for c in set(cut.values())), key=steps_to_go, default=n)
            cut.update(dict.fromkeys(members, last))
    return pd.Series(cut)


def pipe_distance(node: str, target: str, onward: dict[str, str], length: dict[str, float]) -> float:
    """Feet of pipe from a node down to another; 0 if the water never passes it."""
    total = 0.0
    while node != target:
        if node not in onward:
            return 0.0
        total, node = total + length[node], onward[node]
    return total


def main() -> None:
    pipes, nodes = load()
    every = gpd.read_file(AREA, layer="all_pipes")
    city = gpd.read_file(AREA, layer="boundary")
    network = set(every.upstream_nodeid) | set(every.downstream_nodeid)
    big_last = every.sort_values("height", na_position="first")  # where a node has two ways out, keep the larger
    onward = dict(zip(big_last.upstream_nodeid, big_last.downstream_nodeid, strict=True))
    length = dict(zip(big_last.upstream_nodeid, big_last["length"], strict=True))

    inlets = gpd.read_file(RAW / "inlets.gpkg").drop_duplicates("assetid").set_index("assetid")
    inlets = inlets[inlets.lifecyclestatus == IN_SERVICE]
    system = Pipes(load_mains(), network)
    fate = [system.follow(i, p) for i, p in inlets.geometry.items()]
    inlets[["drains", "enters"]] = fate

    with rasterio.open(RAW / "dem_1m.tif") as dem:
        z, transform, crs = dem.read(1), dem.transform, dem.crs

    def ground(points: gpd.GeoSeries) -> np.ndarray:
        """Terrain level in feet; NaN off the map."""
        at = points.to_crs(crs)
        r, c = (np.asarray(k, dtype=int) for k in rasterio.transform.rowcol(transform, at.x, at.y))
        on = (r >= 0) & (r < z.shape[0]) & (c >= 0) & (c < z.shape[1])
        level = np.full(len(at), np.nan)
        level[on] = z[r[on], c[on]] / FT
        return level

    # A drain that ends inside the area, on the ground or at a dead end, gives its water back to the streets. Its
    # inlet is left out, so that its ground drains on to the next one. Drains that reach the river are kept.
    tops = {n: shapely.Point(g.coords[0][:2]) for n, g in zip(every.upstream_nodeid, every.geometry, strict=True)}
    ends = {n: shapely.Point(g.coords[-1][:2]) for n, g in zip(every.downstream_nodeid, every.geometry, strict=True)}
    points = gpd.GeoSeries({**tops, **ends}, crs=every.crs)
    area = city.union_all()
    exits = gpd.GeoSeries([system.end.get(n, i) for n, i in zip(inlets.enters, inlets.geometry, strict=True)],
                          index=inlets.index, crs=every.crs)  # fmt: skip
    river = ground(points[[OUTFALL]])[0] + RIVER_BANK
    to_river = (inlets.drains == "other") & (ground(exits) < river)
    lost = (inlets.drains != "ours") & inlets.within(area) & exits.within(area) & ~to_river
    print(f"{(inlets.drains == 'ours').sum()} inlets drain to {OUTFALL}; {lost.sum()} in the area drain back to it")
    inlets = inlets[~lost]

    def burn(shapes_and_values, dtype="int32"):
        return rasterize(shapes_and_values, out_shape=z.shape, transform=transform, dtype=dtype)

    # Label 1 is the edge of the terrain; inlet k has label k + 2
    marks = burn((g.buffer(INLET_RADIUS), k + 2) for k, g in enumerate(inlets.to_crs(crs).geometry))
    marks[[0, -1], :] = marks[:, [0, -1]] = 1
    label = watershed(z, marks, connectivity=2)
    inlets["acres"] = np.bincount(label.ravel(), minlength=len(inlets) + 2)[2:] / ACRE

    ours = inlets[inlets.drains == "ours"].copy()
    cut = group(ours.groupby("enters").acres.sum(), onward)
    ours["outlet"] = ours.enters.map(cut)
    modelled = set(nodes.index)

    def first_modelled(n: str) -> str:
        while n not in modelled:
            n = onward[n]
        return n

    ours["node"] = ours.enters.map(first_modelled)
    order = ours.groupby("outlet").acres.sum().index
    names = {outlet: f"S{k + 1:03d}" for k, outlet in enumerate(order)}
    ours["subcatchment"] = ours.outlet.map(names)

    number = np.zeros(len(inlets) + 2, dtype="int32")
    number[inlets.index.get_indexer(ours.index) + 2] = ours.subcatchment.str[1:].astype(int)
    zone = number[label]  # 0 where the water goes elsewhere

    # Distance to the outlet: along streets that run north-south and east-west, then along the pipes
    in_pipe = np.array([pipe_distance(a, b, onward, length) for a, b in zip(ours.enters, ours.outlet, strict=True)])
    pipe_part = np.zeros(len(inlets) + 2)
    pipe_part[inlets.index.get_indexer(ours.index) + 2] = in_pipe
    distance = np.full(z.shape, np.nan)
    for k, window in enumerate(find_objects(label), start=1):
        if window is None or number[k] == 0:
            continue
        own = label[window] == k
        steps, _ = MCP(np.where(own, 1.0, -1.0), fully_connected=False).find_costs(
            np.argwhere(own & (marks[window] == k))
        )
        steps[~np.isfinite(steps)] = np.nan  # cells joined to the rest only at a corner
        distance[window][own] = steps[own] / FT + pipe_part[k]
    unreached = np.isnan(distance[zone > 0]).mean()
    if unreached > 0.02:
        raise RuntimeError(f"no flow path for {unreached:.1%} of the ground")

    paved = gpd.read_file(RAW / "impervious.gpkg").to_crs(crs)
    paved = burn((g, 1) for g in paved.geometry[paved.IMPERVIOUS_TYPE != "Pervious"])
    use = gpd.read_file(RAW / "landuse.gpkg").to_crs(crs)
    parcel = burn((g, 1 + int(c)) for g, c in zip(use.geometry, use.CPD_LANDUSE.isin(COMMERCIAL), strict=True))
    outlet_level = dict(zip(names, ground(points[list(names)]), strict=True))

    rows = []
    for outlet, name in names.items():
        r, c = np.nonzero(zone == int(name[1:]))
        far = np.nanargmax(distance[r, c])
        off_centre = (r - r.mean()) ** 2 + (c - c.mean()) ** 2
        middle = np.argmin(np.where(np.isnan(distance[r, c]), np.inf, off_centre))
        reach = float(distance[r[far], c[far]])
        fall = float(z[r[far], c[far]] / FT - outlet_level[outlet])
        on_parcels = parcel[r, c][parcel[r, c] > 0]
        rows.append(
            dict(
                subcatchment=name,
                outlet=outlet,
                acres=len(r) / ACRE,
                impervious_pct=100 * paved[r, c].mean(),
                commercial_pct=100 * (on_parcels == 2).mean() if len(on_parcels) else 0.0,
                flow_length_ft=reach,
                centroid_length_ft=float(distance[r[middle], c[middle]]),
                slope_pct=100 * fall / reach,
            )
        )
    table = pd.DataFrame(rows).set_index("subcatchment")

    outlines = {}
    for shape, value in shapes(zone, mask=zone > 0, transform=transform):
        outlines.setdefault(f"S{int(value):03d}", []).append(shapely.geometry.shape(shape))
    outline = gpd.GeoSeries({k: shapely.union_all(v) for k, v in outlines.items()}, crs=crs).reindex(table.index)
    outline = gpd.GeoSeries(shapely.coverage_simplify(outline.to_numpy(), 2.0), index=table.index, crs=crs)
    subs = gpd.GeoDataFrame(table.round(2), geometry=outline.to_crs(every.crs))

    loads = ours.groupby(["subcatchment", "node"]).acres.sum().reset_index()
    loads["share"] = loads.acres / loads.groupby("subcatchment").acres.transform("sum")

    SUBCATCHMENTS.unlink(missing_ok=True)
    subs.reset_index().to_file(SUBCATCHMENTS, layer="subcatchments", driver="GPKG")
    kept = ["enters", "node", "subcatchment", "acres", "geometry"]
    ours[kept].round({"acres": 3}).rename_axis("inlet").reset_index().to_file(
        SUBCATCHMENTS, layer="inlets", driver="GPKG"
    )
    loads.round({"acres": 3, "share": 5}).to_csv(LOADS, index=False, lineterminator="\n")

    print(f"{len(subs)} sub-catchments, {subs.acres.min():.1f} to {subs.acres.max():.1f} acres, "
          f"{subs.acres.sum():.0f} in all; {loads.node.nunique()} nodes receive water")  # fmt: skip
    print(f"impervious {np.average(subs.impervious_pct, weights=subs.acres):.0f}% overall")
    basins = burn((g, k + 1) for k, g in enumerate(city.to_crs(crs).geometry))
    mine = zone > 0
    both, only_ours, only_theirs = (
        k.sum() / ACRE for k in (mine & (basins > 0), mine & (basins == 0), ~mine & (basins > 0))
    )
    print(
        f"against the city's sub-basins: {both:.0f} acres in both, "
        f"{only_ours:.0f} only ours, {only_theirs:.0f} only theirs"
    )
    check = city.assign(measured=[100 * paved[basins == k + 1].mean() for k in range(len(city))])
    print(check[["SUBBASIN_ID", "AREA_AC", "IMPERVIOUS", "measured"]].round(0).to_string(index=False))
    draw(subs, pipes, every, city)


def draw(subs: gpd.GeoDataFrame, pipes: gpd.GeoDataFrame, every: gpd.GeoDataFrame, city: gpd.GeoDataFrame) -> None:
    fig, ax = plt.subplots(figsize=(10, 6.4), dpi=200)
    subs.plot(ax=ax, column="impervious_pct", cmap="Oranges", vmin=0, vmax=100, ec="white", lw=0.9, legend=True,
              legend_kwds=dict(shrink=0.45, label="Impervious (%)", pad=0.01))  # fmt: skip
    city.dissolve().boundary.plot(ax=ax, color="#191919", lw=0.9, ls="--", label="The city's sub-basins")
    every.plot(ax=ax, color="#7f8b99", lw=0.5, label="Smaller pipe, not modelled")
    pipes.plot(ax=ax, color="#1b5fae", lw=1.5, label="Modelled pipe")
    end = pipes.geometry[pipes.to_node == OUTFALL].iloc[0].coords[-1]
    ax.plot(*end[:2], "^", color="#191919", ms=9, ls="", label="Outfall to the South Platte River")
    x0, y0, x1, y1 = city.total_bounds
    ax.plot([x0, x0 + 1000], [y0 + 150] * 2, color="#191919", lw=2.5)
    ax.text(x0 + 500, y0 + 220, "1,000 ft", fontsize=8.5, ha="center")
    ax.annotate("N", (x1 - 150, y1 + 250), (x1 - 150, y1 - 350), fontsize=11, ha="center", va="top",
                arrowprops={"arrowstyle": "-|>", "color": "#191919"})  # fmt: skip
    ax.legend(fontsize=8.5, frameon=False, loc="lower left", bbox_to_anchor=(0, 0.1))
    ax.set_aspect("equal")
    ax.axis("off")
    fig.tight_layout()
    fig.savefig(MAP, bbox_inches="tight")
    plt.close(fig)


if __name__ == "__main__":
    main()
