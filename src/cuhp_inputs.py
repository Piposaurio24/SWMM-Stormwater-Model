"""Prepare the inputs for the CUHP workbook: one row per sub-catchment, and the design rainfall (step 7).

    python src/cuhp_inputs.py

Writes cuhp/subcatchments.csv and cuhp/rainfall.csv. cuhp/fill_workbook.ps1 then copies them into the workbook, and
cuhp/README.md says how to run it.
"""

from __future__ import annotations

import geopandas as gpd
import pandas as pd

from shortlist import ROOT
from subcatchments import SUBCATCHMENTS

CUHP = ROOT / "cuhp"
INPUTS = CUHP / "subcatchments.csv"
RAINFALL = CUHP / "rainfall.csv"
RAINGAGE = "Denver"
MILE = 5280.0

# Mile High Flood District manual, tables 6-6 and 6-7. Groups C and D share the same infiltration values.
PERVIOUS_STORAGE = 0.35  # in, lawn grass
IMPERVIOUS_STORAGE = 0.1  # in, paved areas and flat roofs
INFILTRATION = dict(initial_in_hr=3.0, decay_per_s=0.0018, final_in_hr=0.5)

# Return period: (1-hour, 6-hour depth in inches, source). Only the storms marked run are used; the workbook wants
# every row filled in. The 6-hour depths have no effect on an area this small.
DENVER = "Denver criteria (2024), table 5-1"
NOAA = "NOAA Atlas 14 at 39.763, -105.020; not run"
RAIN = {
    2: (0.83, 1.26, DENVER),
    5: (1.09, 1.64, DENVER),
    10: (1.33, 1.99, DENVER),
    25: (1.64, 2.43, NOAA),
    50: (1.99, 2.96, DENVER + "; not run"),
    100: (2.31, 3.43, DENVER),
    500: (3.04, 4.49, NOAA),
}
STORMS = (2, 5, 10, 100)


def inputs(subs: pd.DataFrame) -> pd.DataFrame:
    """The workbook's required columns, in its order and units."""
    return pd.DataFrame(
        {
            "raingage": RAINGAGE,
            "area_mi2": (subs.acres / 640).round(6),
            "centroid_length_mi": (subs.centroid_length_ft / MILE).round(5),
            "length_mi": (subs.flow_length_ft / MILE).round(5),
            "slope": (subs.slope_pct / 100).round(5),
            "impervious_pct": subs.impervious_pct.round(1),
            "pervious_storage_in": PERVIOUS_STORAGE,
            "impervious_storage_in": IMPERVIOUS_STORAGE,
            **INFILTRATION,
            "dcia_level": 0,
        },
        index=subs.index,
    )


def questionable(t: pd.DataFrame) -> dict[str, pd.Series]:
    """The workbook's own checks: what it turns red (refuse) and yellow (look again)."""
    middle, shape = t.centroid_length_mi / t.length_mi, t.length_mi**2 / t.area_mi2
    red = (t.area_mi2 <= 0) | (middle < 0.1) | (middle > 0.9) | (shape < 1) | (t.slope <= 0)
    return {
        "red": red,
        "long and narrow (length squared over area above 4)": shape > 4,
        "centroid close to the outlet (under 0.3 of the length)": middle < 0.3,
        "flat or steep (slope under 0.5% or over 6%)": ~t.slope.between(0.005, 0.06),
        "small (under 2 acres)": t.area_mi2 < 2 / 640,
    }


def main() -> None:
    table = inputs(gpd.read_file(SUBCATCHMENTS, layer="subcatchments").set_index("subcatchment"))
    found = questionable(table)
    if found["red"].any():
        raise RuntimeError(f"CUHP would refuse {list(table.index[found['red']])}")
    CUHP.mkdir(exist_ok=True)
    table.to_csv(INPUTS, lineterminator="\n")
    rain = pd.DataFrame.from_dict(RAIN, orient="index", columns=["one_hour_in", "six_hour_in", "source"])
    rain.insert(0, "run", [int(p in STORMS) for p in rain.index])
    rain.rename_axis("return_period_yr").to_csv(RAINFALL, lineterminator="\n")
    print(f"{len(table)} sub-catchments, {table.area_mi2.sum() * 640:.0f} acres, none that CUHP would refuse")
    for what, rows in found.items():
        if rows.any():
            print(f"  yellow: {rows.sum()} {what}")


if __name__ == "__main__":
    main()
