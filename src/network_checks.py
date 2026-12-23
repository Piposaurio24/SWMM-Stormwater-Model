"""Check the study area's pipes, as recorded and with the proposed fixes (steps 2 and 4).

    python src/network_checks.py

Lists missing values, pipes that run uphill, pipes above the ground and pipes that leave a manhole higher than
the water arrives. data/proposed_fixes.csv holds one row per changed value with its reason; nothing here
changes the recorded data.
"""

from __future__ import annotations

import geopandas as gpd
import numpy as np
import pandas as pd

from shortlist import ROOT
from study_area import AREA

FIXES = ROOT / "data" / "proposed_fixes.csv"
FIELDS = ["upelev", "downelev", "width", "height"]
UPHILL_TOLERANCE = 0.05  # ft
STEP_TOLERANCE = 0.1  # ft
SAME = 0.005  # ft; the city records hundredths


def load_pipes() -> gpd.GeoDataFrame:
    pipes = gpd.read_file(AREA, layer="pipes").set_index("assetid")
    pipes[FIELDS] = pipes[FIELDS].where(pipes[FIELDS] > 0)  # the city also writes "unknown" as 0
    return pipes


def load_ground() -> pd.Series:
    return gpd.read_file(AREA, layer="nodes").set_index("node").ground_elevation


def apply_fixes(pipes: gpd.GeoDataFrame, ground: pd.Series, fixes: pd.DataFrame) -> tuple[gpd.GeoDataFrame, pd.Series]:
    """Copies with the fixes made. Stops if a recorded value is no longer what the fix was written for."""
    pipes, ground = pipes.copy(), ground.copy()
    for f in fixes.itertuples():
        on_node = f.field == "ground_elevation"
        now = ground.at[f.record] if on_node else pipes.at[f.record, f.field]
        if not np.isclose(now, f.recorded, rtol=0, atol=SAME, equal_nan=True):
            raise ValueError(f"{f.record}.{f.field} is {now} in the city's data, not {f.recorded}: review the fix")
        if on_node:
            ground.at[f.record] = f.proposed
        else:
            pipes.at[f.record, f.field] = f.proposed
    return pipes, ground


def problems(pipes: gpd.GeoDataFrame, ground: pd.Series) -> dict[str, list[str]]:
    crown_above = pd.concat(
        [
            pipes.upelev + pipes.height / 12 - ground.reindex(pipes.upstream_nodeid).to_numpy(),
            pipes.downelev + pipes.height / 12 - ground.reindex(pipes.downstream_nodeid).to_numpy(),
        ],
        axis=1,
    ).max(axis=1)
    arrives = pipes.groupby("downstream_nodeid").downelev.min()
    leaves = pipes.groupby("upstream_nodeid").upelev.min()
    step = (leaves - arrives).dropna()
    return {
        "missing a value": pipes.index[pipes[FIELDS].isna().any(axis=1)].tolist(),
        "running uphill": pipes.index[pipes.downelev > pipes.upelev + UPHILL_TOLERANCE].tolist(),
        "above the ground": pipes.index[crown_above > 0].tolist(),
        "manholes with the way out higher than the way in": step.index[step > STEP_TOLERANCE].tolist(),
    }


def main() -> None:
    pipes, ground, fixes = load_pipes(), load_ground(), pd.read_csv(FIXES)
    before, after = problems(pipes, ground), problems(*apply_fixes(pipes, ground, fixes))
    print(f"{len(pipes)} pipes; {len(fixes)} proposed changes to {fixes.record.nunique()} records")
    for name in before:
        print(f"{name}: {len(before[name])} as recorded, {len(after[name])} with the fixes {after[name]}")


if __name__ == "__main__":
    main()
