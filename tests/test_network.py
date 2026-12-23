"""The network trace, the choice of pipes to model, and the proposed fixes."""

from collections import defaultdict

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
from pyswmm import Simulation
from shapely.geometry import LineString

from network_checks import FIXES, apply_fixes, load_ground, load_pipes, problems
from shortlist import upstream
from study_area import OUTFALL, modelled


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
    assert not np.isclose(fixes.recorded, fixes.proposed).any()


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
    changed.at["24248STGM", "upelev"] = 5192.0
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
        assert abs(sim.flow_routing_error) < 1
