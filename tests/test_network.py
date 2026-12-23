"""The network trace, the choice of pipes to model, and the proposed fixes."""

from collections import defaultdict

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
from pyswmm import Simulation
from shapely.geometry import LineString

from build_model import (
    bend_losses,
    capacities_in_swmm,
    full_flow,
    junctions_above,
    load,
    routing_error,
    run,
    write_inp,
)
from clean_network import clean, faults
from network_checks import FIXES, SAME, apply_fixes, load_ground, load_pipes, problems
from shortlist import upstream
from study_area import AREA, OUTFALL, modelled


def network(rows):
    """Pipes from (upstream node, downstream node, height in inches, owner)."""
    p = gpd.GeoDataFrame(rows, columns=["upstream_nodeid", "downstream_nodeid", "height", "ownedby"])
    p = p.set_geometry([LineString([(0, 0), (1, 0)])] * len(p))
    p["trunk"] = p.height >= 18
    into = defaultdict(list)
    for i, d in enumerate(p.downstream_nodeid):
        into[d].append(i)
    return p, into


def test_upstream_finds_every_pipe_above_the_outfall_and_no_other():
    p, into = network(
        [("A", "B", 18, "DPUB"), ("C", "B", 18, "DPUB"), ("B", "OUT", 24, "DPUB"), ("B", "X", 18, "DPUB")]
    )
    assert upstream("OUT", into, p.upstream_nodeid.to_numpy()) == {0, 1, 2}


def test_upstream_stops_on_a_loop():
    p, into = network([("A", "B", 18, "DPUB"), ("B", "A", 18, "DPUB"), ("B", "OUT", 24, "DPUB")])
    assert upstream("OUT", into, p.upstream_nodeid.to_numpy()) == {0, 1, 2}


def test_small_pipe_is_modelled_only_below_a_large_one():
    p, into = network([("A", "B", 10, "DPUB"), ("B", "C", 18, "DPUB"), ("C", "OUT", 15, "DPUB")])
    assert modelled(p, into) == {1, 2}


def test_private_pipe_is_modelled_only_if_city_water_reaches_it():
    p, into = network(
        [("TANK", "B", 60, "PRIV"), ("A", "B", 18, "DPUB"), ("B", "C", 21, "PRIV"), ("C", "OUT", 24, "DPUB")]
    )
    assert modelled(p, into) == {1, 2, 3}


@pytest.fixture(scope="module")
def area():
    return load_pipes(), load_ground(), pd.read_csv(FIXES)


def test_every_modelled_pipe_reaches_the_outfall(area):
    pipes = area[0]
    onward = pipes.groupby("upstream_nodeid").downstream_nodeid.first()
    for start in pipes.upstream_nodeid:
        node, steps = start, 0
        while node != OUTFALL:
            node, steps = onward[node], steps + 1
            assert steps <= len(pipes), f"{start} runs in a circle"


def test_every_fix_has_a_reason_and_changes_something(area):
    fixes = area[2]
    assert fixes[["rule", "confidence", "reason"]].notna().all(axis=None)
    assert set(fixes.confidence) <= {"high", "medium", "low"}
    assert not fixes.duplicated(["record", "field"]).any()
    assert not np.isclose(fixes.recorded, fixes.proposed, rtol=0, atol=SAME).any()


def test_fixes_leave_no_gap_no_uphill_pipe_and_none_above_ground(area):
    left = problems(*apply_fixes(*area))
    assert left["missing a value"] == []
    assert left["running uphill"] == []
    assert left["above the ground"] == []


def test_fixes_do_not_put_a_pipe_below_the_next_one(area):
    pipes, ground, fixes = area
    key = "manholes with the way out higher than the way in"
    assert set(problems(*apply_fixes(pipes, ground, fixes))[key]) <= set(problems(pipes, ground)[key])


def test_a_fix_is_refused_when_the_city_data_has_changed(area):
    pipes, ground, fixes = area
    changed = pipes.copy()
    changed.at["24248STGM", "upelev"] += 0.02  # even a small change
    with pytest.raises(ValueError, match="24248STGM.upelev"):
        apply_fixes(changed, ground, fixes)


def test_swmm_runs(tmp_path):
    path = tmp_path / "one_pipe.inp"
    path.write_text(
        "[OPTIONS]\nFLOW_UNITS CFS\nFLOW_ROUTING DYNWAVE\nSTART_DATE 01/01/2026\nEND_DATE 01/01/2026\n"
        "END_TIME 01:00\nROUTING_STEP 5\n[JUNCTIONS]\nA 101 8\n[OUTFALLS]\nOUT 100 FREE\n"
        "[CONDUITS]\nP A OUT 200 0.013 0 0\n[XSECTIONS]\nP CIRCULAR 1.5 0 0 0\n[DWF]\nA FLOW 2\n"
    )
    with Simulation(str(path)) as sim:
        for _ in sim:
            pass
    assert abs(routing_error(path.with_suffix(".rpt").read_text(encoding="utf-8", errors="replace"))) < 1


@pytest.fixture(scope="module")
def cleaned(area):
    pipes, ground, fixes = area
    points = gpd.read_file(AREA, layer="nodes").set_index("node").geometry
    lidar = pd.Series(5300.0, index=points.index)  # the terrain file is a download, so not available here
    return clean(pipes, points, ground, lidar, fixes)


def test_clean_network_is_sound(cleaned):
    pipes, nodes, _ = cleaned
    known = nodes[nodes.ground_source == "city"].index
    inner = pipes[pipes.from_node.isin(known) & pipes.to_node.isin(known)]
    assert (pipes.slope > 0).all()
    assert [f for f in faults(pipes, nodes) if not f.startswith("above the ground")] == []
    assert (nodes.ground[inner.from_node].to_numpy() > (inner.up_invert + inner.height_ft).to_numpy()).all()


def test_pipes_meet_exactly_at_their_nodes(cleaned):
    pipes, nodes, _ = cleaned
    for p in pipes.itertuples():
        assert p.geometry.coords[0] == nodes.geometry[p.from_node].coords[0]
        assert p.geometry.coords[-1] == nodes.geometry[p.to_node].coords[0]


def test_every_changed_value_is_in_the_log(area, cleaned):
    recorded, (pipes, _, log) = area[0], cleaned
    logged = set(zip(log.record, log.field, strict=True))
    for ours, theirs in {"up_invert": "upelev", "down_invert": "downelev"}.items():
        different = ~np.isclose(pipes[ours], recorded[theirs], rtol=0, atol=SAME, equal_nan=True)
        assert {(i, theirs) for i in pipes.index[different]} <= logged


def test_faults_are_found(cleaned):
    pipes, nodes, _ = cleaned
    cut = pipes.drop(index="24202STGM")  # the last pipe before the river
    assert any("cannot reach the outfall" in f for f in faults(cut, nodes))
    uphill = pipes.assign(slope=-0.01)
    assert any("uphill" in f for f in faults(uphill, nodes))


def test_bend_losses_follow_the_table():
    """A pipe going east into one going east, north-east and north; angles of 0, 45 and 90 degrees."""
    for (x, y), loss in {(200, 0): 0.05, (171, 71): 0.38, (100, 100): 1.32}.items():
        rows = dict(
            from_node=["A", "B"], to_node=["B", "OUT"], width_ft=2.0, height_ft=2.0, slope=0.01, roughness=0.013
        )
        p = gpd.GeoDataFrame(
            rows | {"shape": "CIRCULAR"}, geometry=[LineString([(0, 0), (100, 0)]), LineString([(100, 0), (x, y)])]
        )
        assert bend_losses(p).tolist() == pytest.approx([loss, 0], abs=0.01)


def test_saved_clean_network_is_up_to_date(cleaned):
    saved, fresh = load()[0], cleaned[0]
    assert saved.index.tolist() == fresh.index.tolist()
    columns = ["up_invert", "down_invert", "length_ft", "height_ft", "width_ft", "roughness"]
    assert np.allclose(saved[columns], fresh[columns], rtol=0, atol=SAME)


def test_steady_flow_adds_up_down_the_network(tmp_path):
    pipes, nodes = load()
    inflow, inp = 0.1, tmp_path / "steady.inp"
    write_inp(inp, pipes, nodes, inflow)
    got, expected = run(inp), junctions_above(pipes) * inflow
    known = expected.dropna().index
    assert len(known) > 200
    assert got["flow"][known].to_numpy() == pytest.approx(expected[known].to_numpy(), rel=0.001)
    assert got["flow"]["24202STGM"] == pytest.approx(inflow * (len(nodes) - 1), rel=0.001)
    assert abs(got["error"]) < 1
    assert got["flooded"].sum() == 0
    ratio = capacities_in_swmm(got["report"]).reindex(pipes.index) / full_flow(pipes)
    assert ratio.between(0.9, 1.1).all()
