"""Write the SWMM model from the clean network and test it with a steady flow (step 5).

    python src/build_model.py

Writes model/west_highland.inp (the network, no water yet) and model/steady_test.inp (the same small flow into
every junction). Runs the test and compares the flow in each pipe with the one added up by hand. Never edit the
.inp files: change the data or this script and run it again.
"""

from __future__ import annotations

import re
import tempfile
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from pyswmm import Links, Nodes, Simulation

from clean_network import CLEAN, SHAPES
from shortlist import ROOT

MODEL = ROOT / "model" / "west_highland.inp"
STEADY = ROOT / "model" / "steady_test.inp"
# Loss at a manhole by the angle the water turns through; manhole floor not shaped.
# Table 7-11, Urban Storm Drainage Criteria Manual, Volume 1 (January 2016)
BEND_ANGLE = [0, 22.5, 45, 60, 90]
BEND_LOSS = [0.05, 0.13, 0.38, 0.63, 1.32]
STEADY_FILL = 0.5  # share of its full capacity used in the most loaded pipe of the steady test
HOURS = 6
OPTIONS = {
    "FLOW_UNITS": "CFS",
    "FLOW_ROUTING": "DYNWAVE",
    "LINK_OFFSETS": "ELEVATION",
    "ALLOW_PONDING": "NO",
    "START_DATE": "01/01/2026",
    "START_TIME": "00:00:00",
    "REPORT_START_DATE": "01/01/2026",
    "REPORT_START_TIME": "00:00:00",
    "END_DATE": "01/01/2026",
    "END_TIME": f"{HOURS:02d}:00:00",
    "REPORT_STEP": "00:01:00",
    "ROUTING_STEP": "1",
    "VARIABLE_STEP": "0.75",
    "MINIMUM_STEP": "0.1",
    "INERTIAL_DAMPING": "PARTIAL",
    "NORMAL_FLOW_LIMITED": "BOTH",
    "SURCHARGE_METHOD": "EXTRAN",
    "MAX_TRIALS": "20",
    "HEAD_TOLERANCE": "0.001",
}


def load() -> tuple[gpd.GeoDataFrame, gpd.GeoDataFrame]:
    return (
        gpd.read_file(CLEAN, layer="pipes").set_index("pipe"),
        gpd.read_file(CLEAN, layer="nodes").set_index("node"),
    )


def full_area(pipes: pd.DataFrame) -> pd.Series:
    """Cross-section (square ft) of each pipe."""
    box = pipes.width_ft * pipes.height_ft
    return box.where(pipes["shape"] == "RECT_CLOSED", box * np.pi / 4)


def full_flow(pipes: pd.DataFrame) -> pd.Series:
    """Flow (cfs) of each pipe just full, by Manning's equation."""
    w, h = pipes.width_ft, pipes.height_ft
    box = pipes["shape"] == "RECT_CLOSED"
    area = full_area(pipes)
    # Ramanujan's perimeter of an ellipse; exact for a circle
    oval = np.pi * (3 * (w + h) - np.sqrt((3 * w + h) * (w + 3 * h))) / 2
    radius = area / np.where(box, 2 * (w + h), oval)
    return 1.486 / pipes.roughness * area * radius ** (2 / 3) * np.sqrt(pipes.slope)


def narrowing(pipes: pd.DataFrame) -> pd.DataFrame:
    """Pipes that are smaller than one above them and carry less when full, tightest first."""
    p = pd.DataFrame({"to_node": pipes.to_node, "from_node": pipes.from_node, "size": full_area(pipes)}).assign(
        capacity=full_flow(pipes)
    )
    pairs = (
        p.rename_axis("above")
        .reset_index()
        .merge(p.rename_axis("pipe").reset_index(), left_on="to_node", right_on="from_node", suffixes=("_above", ""))
    )
    pairs = pairs[(pairs["size"] < 0.98 * pairs.size_above) & (pairs.capacity < pairs.capacity_above)]
    return pairs.assign(share=pairs.capacity / pairs.capacity_above).sort_values("share")[["pipe", "above", "share"]]


def _heading(line, at_end: bool) -> np.ndarray:
    """Direction of the pipe over its last (or first) 10 ft."""
    reach = min(10.0, line.length / 2)
    a, b = (line.length - reach, line.length) if at_end else (0.0, reach)
    a, b = line.interpolate(a), line.interpolate(b)
    v = np.array([b.x - a.x, b.y - a.y])
    return v / np.linalg.norm(v)


def bend_losses(pipes: gpd.GeoDataFrame) -> pd.Series:
    """Loss coefficient at the downstream end of each pipe; none where it ends at the river."""
    capacity = full_flow(pipes)
    main_out = capacity.groupby(pipes.from_node).idxmax()
    losses = {}
    for i, p in pipes.iterrows():
        if p.to_node not in main_out.index:
            losses[i] = 0.0
            continue
        onward = pipes.geometry[main_out[p.to_node]]
        turn = np.degrees(np.arccos(np.clip(_heading(p.geometry, True) @ _heading(onward, False), -1, 1)))
        losses[i] = float(np.interp(turn, BEND_ANGLE, BEND_LOSS))
    return pd.Series(losses).round(2)


def write_inp(
    path: Path, pipes: gpd.GeoDataFrame, nodes: gpd.GeoDataFrame, inflow: float = 0.0, losses: bool = True
) -> None:
    """The network as a SWMM input file, with a constant inflow (cfs) at every junction."""
    junctions, outfalls = nodes[nodes["type"] == "junction"], nodes[nodes["type"] == "outfall"]
    k = bend_losses(pipes)
    lines = [
        "[TITLE]",
        ";;West Highland storm drains, Denver. Written by src/build_model.py: do not edit by hand.",
        ";;Academic study, not for design.",
        "\n[OPTIONS]",
        *(f"{name:<22}{value}" for name, value in OPTIONS.items()),
        "\n[JUNCTIONS]\n;;Name  Invert(ft)  Depth to ground(ft)  Initial  Surcharge  Ponded",
        *(f"{n.Index} {n.invert:.2f} {n.ground - n.invert:.2f} 0 0 0" for n in junctions.itertuples()),
        "\n[OUTFALLS]\n;;Name  Invert(ft)  Type",
        *(f"{n.Index} {n.invert:.2f} FREE" for n in outfalls.itertuples()),
        "\n[CONDUITS]\n;;Name  From  To  Length(ft)  n  Inlet(ft)  Outlet(ft)  Initial  Max",
        *(
            f"{p.Index} {p.from_node} {p.to_node} {p.length_ft:.2f} {p.roughness} {p.up_invert:.2f} "
            f"{p.down_invert:.2f} 0 0"
            for p in pipes.itertuples()
        ),
        "\n[XSECTIONS]\n;;Link  Shape  Height(ft)  Width(ft)",
        *(
            f"{p.Index} {p.shape} {p.height_ft:.4f} {0 if p.shape == 'CIRCULAR' else p.width_ft:.4f} 0 0 1"
            for p in pipes.itertuples()
        ),
    ]
    if losses:
        lines += ["\n[LOSSES]\n;;Link  Entry  Exit  Average", *(f"{i} 0 {v:.2f} 0" for i, v in k.items() if v > 0)]
    if inflow:
        lines += ["\n[INFLOWS]\n;;Node  FLOW  Series  Type  Mfactor  Sfactor  Baseline(cfs)"]
        lines += [f'{n} FLOW "" FLOW 1 1 {inflow:.4f}' for n in junctions.index]
    lines += [
        "\n[REPORT]\nINPUT YES\nCONTROLS NO\nNODES NONE\nLINKS NONE",
        "\n[MAP]\nUNITS Feet",
        "\n[COORDINATES]",
        *(f"{n.Index} {n.geometry.x:.2f} {n.geometry.y:.2f}" for n in nodes.itertuples()),
        "\n[VERTICES]",
        *(f"{p.Index} {c[0]:.2f} {c[1]:.2f}" for p in pipes.itertuples() for c in p.geometry.coords[1:-1]),
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="ascii", newline="\n")


def junctions_above(pipes: pd.DataFrame) -> pd.Series:
    """How many junctions drain into each pipe; missing where a split upstream makes the share unknown."""
    into = pipes.groupby("to_node").from_node.agg(list).to_dict()
    onward = pipes.groupby("from_node").to_node.agg(list).to_dict()

    def reach(start: str, step: dict[str, list[str]]) -> set[str]:
        seen, stack = {start}, [start]
        while stack:
            for n in step.get(stack.pop(), ()):
                if n not in seen:
                    seen.add(n)
                    stack.append(n)
        return seen

    count = pd.Series({i: float(len(reach(n, into))) for i, n in pipes.from_node.items()})
    for node, ways in onward.items():
        if len(ways) > 1:
            branches = [reach(w, onward) for w in ways]
            partly = set.union(*branches) - set.intersection(*branches)
            count[pipes.from_node.isin(partly | {node})] = np.nan
    return count


def routing_error(report: str) -> float:
    """SWMM's flow balance error (%), from its report. pyswmm's own figure isn't final until the run has closed."""
    return float(re.search(r"Flow Routing Continuity.*?Continuity Error \(%\) \.+\s+(\S+)", report, re.S)[1])


def run(inp: Path) -> dict:
    """Final flow and depth in each pipe, highest water at each node, flooding, and SWMM's flow balance."""
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "run.rpt"
        with Simulation(str(inp), str(report), str(Path(tmp) / "run.out")) as sim:
            links, nodes = list(Links(sim)), list(Nodes(sim))
            sim.step_advance(300)  # hand control back every 5 minutes, not every step
            for _ in sim:
                flow = {k.linkid: k.flow for k in links}
                depth = {k.linkid: k.depth for k in links}
                head = {n.nodeid: n.head for n in nodes}
            flooded = {n.nodeid: n.statistics["flooding_volume"] for n in nodes}
        text = report.read_text(encoding="utf-8", errors="replace")
    return {
        "flow": pd.Series(flow),
        "depth": pd.Series(depth),
        "head": pd.Series(head),
        "flooded": pd.Series(flooded),
        "error": routing_error(text),
        "report": text,
    }


def capacities_in_swmm(report: str) -> pd.Series:
    """The full flow SWMM works out for each pipe, from its report."""
    rows = report.split("Cross Section Summary")[1].splitlines()
    found = {f[0]: float(f[-1]) for f in map(str.split, rows) if len(f) == 8 and f[1] in SHAPES.values()}
    return pd.Series(found)


def main() -> None:
    pipes, nodes = load()
    write_inp(MODEL, pipes, nodes)

    capacity, above = full_flow(pipes), junctions_above(pipes)
    # Round down to a hundredth, so the number can be checked by hand
    inflow = np.floor((STEADY_FILL * capacity / above).min() * 100) / 100
    write_inp(STEADY, pipes, nodes, inflow)
    got = run(STEADY)

    expected = above * inflow
    off = (got["flow"].reindex(pipes.index) - expected).abs() / expected
    swmm_capacity = capacities_in_swmm(got["report"]).reindex(pipes.index)
    print(f"{MODEL.relative_to(ROOT)}: {len(pipes)} pipes, {(nodes['type'] == 'junction').sum()} junctions, 1 outfall")
    tight = narrowing(pipes)
    print(f"{len(tight)} pipes narrow and carry less than the one above, the tightest {tight['pipe'].iloc[0]}")
    print(f"steady test: {inflow} cfs into every junction, {inflow * (len(nodes) - 1):.2f} cfs in all")
    print(f"  flow balance error {got['error']:.3f}%, flooded nodes {(got['flooded'] > 0).sum()}")
    print(f"  largest difference from the hand sum: {off.max():.2%} over {off.notna().sum()} pipes")
    print(f"  capacity, SWMM against Manning by hand: {(swmm_capacity / capacity - 1).abs().max():.1%} at most")


if __name__ == "__main__":
    main()
