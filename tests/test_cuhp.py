"""The inputs prepared for CUHP and the reading of its results."""

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest

from cuhp_inputs import INPUTS, RAIN, RAINFALL, STORMS, inputs, questionable
from hydrographs import faults, read, result_file
from soils import group_shares
from subcatchments import SUBCATCHMENTS


def test_saved_inputs_match_the_subcatchments():
    subs = gpd.read_file(SUBCATCHMENTS, layer="subcatchments").set_index("subcatchment")
    saved = pd.read_csv(INPUTS, index_col="subcatchment")
    pd.testing.assert_frame_equal(saved, inputs(subs))
    assert saved.area_mi2.sum() * 640 == pytest.approx(subs.acres.sum(), rel=1e-4)
    assert saved.length_mi.to_numpy() * 5280 == pytest.approx(subs.flow_length_ft.to_numpy(), rel=1e-3)
    assert not questionable(saved)["red"].any()


def test_rainfall_grows_with_the_storm_as_the_workbook_requires():
    rain = pd.read_csv(RAINFALL, index_col="return_period_yr")
    assert rain.index.tolist() == [2, 5, 10, 25, 50, 100, 500]
    assert rain.index[rain.run == 1].tolist() == list(STORMS)
    assert (rain[["one_hour_in", "six_hour_in"]].diff().iloc[1:] > 0).all(axis=None)
    assert (rain.six_hour_in > rain.one_hour_in).all()


def test_bad_shapes_are_found():
    good = dict(area_mi2=0.01, centroid_length_mi=0.08, length_mi=0.18, slope=0.02)
    t = pd.DataFrame([good, good | {"length_mi": 0.05}, good | {"slope": 0}, good | {"length_mi": 0.25}])
    found = questionable(t)
    assert found["red"].tolist() == [False, True, True, False]
    assert found["long and narrow (length squared over area above 4)"].tolist() == [False, False, False, True]


def test_soil_groups_leave_out_pavement():
    parts = pd.DataFrame(
        [("1", "Urban land", "50", None), ("1", "Elyria", "40", "C"), ("1", "Racas", "10", "C/D")],
        columns=["mukey", "compname", "comppct_r", "hydgrp"],
    )
    assert group_shares(parts).loc["1"].tolist() == [0, 0, 80, 20]


NAMES = ["S001", "S002"]


def write_results(folder, storm, scale=1.0, names=NAMES, volume=1.0):
    """A result workbook laid out as CUHP 2.0.2 writes it: two triangular hydrographs of a 10-minute time step."""
    flow = scale * np.array([5.0, 10.0, 5.0, 0.0])
    storms = [[None] * 3 for _ in range(5)] + [["time in minutes", *names]]
    storms += [[10 * (k + 1), q, 2 * q] for k, q in enumerate(flow)]
    table = [[None] * 17 for _ in range(5)]
    for k, name in enumerate(names, start=1):
        row = [name] + [1.0] * 16
        ft3 = k * flow.sum() * 600
        row[1], row[11], row[12], row[14], row[15] = None, 0.1 * scale, ft3 * volume, k * flow.max(), ft3
        table.append(row)
    path = result_file(storm, folder)
    with pd.ExcelWriter(path) as book:
        pd.DataFrame(storms).to_excel(book, sheet_name="Storm Hydrographs", header=False, index=False)
        pd.DataFrame(table).to_excel(book, sheet_name="Calculated Parameters", header=False, index=False)
    return read(path)


def test_results_are_read_as_cuhp_lays_them_out(tmp_path):
    flows, summary = write_results(tmp_path, 2)
    assert flows.index.tolist() == [10, 20, 30, 40]
    assert flows["S002"].tolist() == [10, 20, 10, 0]
    assert summary.peak_cfs.to_dict() == {"S001": 10, "S002": 20}
    assert summary.runoff_in.tolist() == [0.1, 0.1]


def test_faults_in_the_results_are_found(tmp_path):
    good = {2: write_results(tmp_path, 2), 5: write_results(tmp_path, 5, scale=2)}
    assert faults(good, NAMES) == []
    assert "not those of" in faults(good, ["S001", "S003"])[0]
    assert "smaller peak" in faults(good | {5: write_results(tmp_path, 5, scale=0.5)}, NAMES)[0]
    assert "gain or lose" in faults(good | {5: write_results(tmp_path, 5, scale=2, volume=1.2)}, NAMES)[0]
    assert "more runoff than rain" in faults(good | {5: write_results(tmp_path, 5, scale=20)}, NAMES)[0]


def test_every_storm_has_its_rain_and_a_result_file():
    assert [result_file(s).name for s in STORMS] == [
        f"{k}_Ex_{s}yr_0mi^2_west_highland.xlsx" for k, s in enumerate(STORMS, start=1)
    ]
    assert set(STORMS) <= set(RAIN)
