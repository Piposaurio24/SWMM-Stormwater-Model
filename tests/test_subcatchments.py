"""Following inlets through the pipes, grouping them, and the saved sub-catchments."""

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
import shapely
from shapely.geometry import LineString, MultiPolygon, Point, box

from build_model import load
from download_surface import restore_holes, ringed_area
from study_area import AREA
from subcatchments import LOADS, MIN_ACRES, SUBCATCHMENTS, Pipes, group, pipe_distance


def pipes(rows):
    """Pipes from (upstream node, downstream node, start, end)."""
    p = pd.DataFrame(rows, columns=["upstream_nodeid", "downstream_nodeid", "a", "b"])
    return gpd.GeoDataFrame(p, geometry=[LineString([a, b]) for a, b in zip(p.a, p.b, strict=True)])


SYSTEM = Pipes(
    pipes(
        [
            ("M1", "M2", (0, 0), (100, 0)),
            ("M2", "1STOF", (100, 0), (200, 0)),
            ("I1", "M1", (0, 50), (0, 0)),
            ("I2", "TAP", (50, 50), (50, 0.5)),  # joins M1-M2 partway along, at no manhole
            ("I3", "9STOF", (500, 0), (600, 0)),
            ("I4", "DEAD", (500, 500), (600, 500)),
            ("I5", "I6", (800, 0), (900, 0)),
            ("I6", "I5", (900, 0), (800, 0)),
        ]
    ),
    network={"M1", "M2", "1STOF"},
)


@pytest.mark.parametrize(
    ("inlet", "at", "expected"),
    [
        ("I1", (0, 50), ("ours", "M1")),
        ("I2", (50, 50), ("ours", "M1")),
        ("I3", (500, 0), ("other", "9STOF")),
        ("I4", (500, 500), ("unknown", "DEAD")),
        ("LOOSE", (900, 900), ("unknown", "LOOSE")),
    ],
)
def test_an_inlet_is_followed_to_where_its_water_goes(inlet, at, expected):
    assert SYSTEM.follow(inlet, Point(at)) == expected


def test_following_pipes_in_a_circle_stops():
    assert SYSTEM.follow("I5", Point(800, 0))[0] == "unknown"


def test_grouping_cuts_at_the_minimum_and_loses_no_inlet():
    onward = {"A": "B", "B": "C", "C": "D", "D": "OUT", "X": "D"}
    acres = pd.Series({"A": 2.0, "B": 2.0, "C": 2.0, "D": 1.0, "X": 6.0})
    cut = group(acres, onward, minimum=5)
    assert cut.to_dict() == {"A": "C", "B": "C", "C": "C", "X": "X", "D": cut["D"]}
    assert cut["D"] in {"C", "X"}  # too small to stand alone at the outfall, so it joins a neighbour


def test_pipe_distance():
    onward, length = {"A": "B", "B": "C"}, {"A": 10.0, "B": 20.0}
    assert pipe_distance("A", "C", onward, length) == 30
    assert pipe_distance("C", "A", onward, length) == 0


def test_holes_sent_as_solid_pieces_are_restored():
    """A street around two blocks, one with a paved yard inside it, as the city's server sends it."""
    clockwise = [box(0, 0, 100, 100, ccw=False), box(20, 20, 30, 30, ccw=False)]
    holes = [box(10, 10, 40, 40, ccw=True), box(50, 50, 90, 90, ccw=True)]
    sent = MultiPolygon([clockwise[0], holes[0], clockwise[1], holes[1]])
    true = 100 * 100 - 30 * 30 - 40 * 40 + 10 * 10
    fixed = restore_holes(gpd.GeoSeries([sent, box(0, 0, 5, 5)]))
    assert ringed_area(sent) == true
    assert fixed.area.tolist() == [true, 25]
    assert not fixed[0].contains(Point(60, 60))


@pytest.fixture(scope="module")
def saved():
    subs = gpd.read_file(SUBCATCHMENTS, layer="subcatchments").set_index("subcatchment")
    return subs, gpd.read_file(SUBCATCHMENTS, layer="inlets"), pd.read_csv(LOADS)


def test_saved_subcatchments_are_sound(saved):
    subs, inlets, _ = saved
    assert subs.is_valid.all()
    assert subs.notna().all(axis=None)
    assert subs.acres.min() >= MIN_ACRES
    assert subs.acres.max() < 90  # small enough for the Rational Method check in step 9
    assert subs.impervious_pct.between(5, 95).all()
    assert (subs.slope_pct > 0).all()
    assert (subs.centroid_length_ft < subs.flow_length_ft).all()
    assert subs.area.to_numpy() / 43560 == pytest.approx(subs.acres.to_numpy(), rel=0.02)
    assert shapely.union_all(subs.geometry).area == pytest.approx(subs.area.sum(), rel=0.001)  # no overlaps
    assert inlets.groupby("subcatchment").acres.sum().to_numpy() == pytest.approx(subs.acres.to_numpy(), abs=0.05)


def test_saved_subcatchments_cover_the_citys_sub_basins(saved):
    city = gpd.read_file(AREA, layer="boundary").union_all()
    ours = shapely.union_all(saved[0].geometry)
    assert ours.intersection(city).area / city.area > 0.9
    assert ours.difference(city).area / city.area < 0.05


def test_every_share_goes_to_a_modelled_node_and_they_add_up(saved):
    subs, _, loads = saved
    assert set(loads.node) <= set(load()[1].index)
    assert set(loads.subcatchment) == set(subs.index)
    assert np.allclose(loads.groupby("subcatchment").share.sum(), 1, atol=1e-4)
    assert loads.acres.sum() == pytest.approx(subs.acres.sum(), rel=0.001)
