"""Collect the hydrographs from the CUHP result workbooks into one table, and check them (step 7).

    python src/hydrographs.py

Run it after CUHP (cuhp/README.md). Reads cuhp/N_Ex_Pyr_0mi^2_west_highland.xlsx, one per storm. Writes
data/processed/hydrographs.csv (storm, sub-catchment, minute, flow) and runoff.csv (peak and volume of each).
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

from cuhp_inputs import CUHP, INPUTS, RAIN, STORMS
from shortlist import ROOT

HYDROGRAPHS = ROOT / "data" / "processed" / "hydrographs.csv"
RUNOFF = ROOT / "data" / "processed" / "runoff.csv"
LOST = 0.05  # largest difference allowed between the runoff's volume and its hydrograph's
IN_2_HOURS = 1.2  # no storm in the workbook drops more than this many times its 1-hour depth


def result_file(storm: int, folder: Path = CUHP) -> Path:
    """The name CUHP gives the results of a storm in its Multiple Runs table."""
    return folder / f"{STORMS.index(storm) + 1}_Ex_{storm}yr_0mi^2_west_highland.xlsx"


def read(path: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Flow in cfs by minute (rows) and sub-catchment (columns); and each one's runoff in inches, peak and volumes."""
    book = pd.read_excel(path, sheet_name=["Storm Hydrographs", "Calculated Parameters"], header=None)
    flows = book["Storm Hydrographs"].iloc[5:]
    flows.columns = ["minute", *flows.iloc[0, 1:]]
    flows = flows.iloc[1:].dropna(how="all").set_index("minute").astype(float).fillna(0.0)
    flows = flows.loc[:, flows.columns.notna()]
    flows.index = flows.index.astype(int)
    summary = book["Calculated Parameters"].iloc[5:, [0, 11, 12, 14, 15]].dropna()
    summary.columns = ["subcatchment", "runoff_in", "runoff_ft3", "peak_cfs", "hydrograph_ft3"]
    return flows, summary.set_index("subcatchment").astype(float)


def faults(results: dict[int, tuple[pd.DataFrame, pd.DataFrame]], names: list[str]) -> list[str]:
    """What is wrong with the results, in words; empty if nothing is."""
    found = []
    for storm, (flows, summary) in results.items():
        if list(flows.columns) != names or list(summary.index) != names:
            found.append(f"{storm}-year: the sub-catchments are not those of {INPUTS.name}")
            continue
        if not np.allclose(flows.max(), summary.peak_cfs, rtol=0.001, atol=0.01):
            found.append(f"{storm}-year: the hydrographs' peaks differ from the peaks CUHP lists")
        if (flows.iloc[-1] > 0.01 * flows.max()).any():
            found.append(f"{storm}-year: some hydrographs are cut off before they end")
        gap = (summary.hydrograph_ft3 / summary.runoff_ft3 - 1).abs()
        if gap.max() > LOST:
            found.append(f"{storm}-year: {(gap > LOST).sum()} hydrographs gain or lose over {LOST:.0%} of their runoff")
        if (summary.runoff_in > IN_2_HOURS * RAIN[storm][0]).any():
            found.append(f"{storm}-year: more runoff than rain")
    if not found:
        peaks = pd.DataFrame({storm: summary.peak_cfs for storm, (_, summary) in results.items()})
        if (peaks.diff(axis=1).iloc[:, 1:] <= 0).any(axis=None):
            found.append("a larger storm gives some sub-catchments a smaller peak")
    return found


def main() -> None:
    missing = [result_file(s).name for s in STORMS if not result_file(s).exists()]
    if missing:
        sys.exit(f"Not in {CUHP}: {', '.join(missing)}. Run CUHP first; see README.md there.")
    results = {storm: read(result_file(storm)) for storm in STORMS}
    wrong = faults(results, pd.read_csv(INPUTS).subcatchment.tolist())
    if wrong:
        raise RuntimeError("; ".join(wrong))
    flows = pd.concat({storm: f.rename_axis(columns="subcatchment").T.stack() for storm, (f, _) in results.items()})
    flows.rename_axis(["storm_yr", "subcatchment", "minute"]).rename("flow_cfs").round(3).to_csv(
        HYDROGRAPHS, lineterminator="\n"
    )
    runoff = pd.concat({storm: s for storm, (_, s) in results.items()}, names=["storm_yr"])
    runoff.round({"runoff_in": 3, "runoff_ft3": 0, "peak_cfs": 2, "hydrograph_ft3": 0}).to_csv(
        RUNOFF, lineterminator="\n"
    )
    for storm, (f, s) in results.items():
        print(f"{storm:>3}-year: {s.runoff_ft3.sum() / 43560:.0f} acre-ft of runoff; peaks {s.peak_cfs.min():.1f} to "
              f"{s.peak_cfs.max():.1f} cfs; all together at most {f.sum(axis=1).max():.0f} cfs")  # fmt: skip


if __name__ == "__main__":
    main()
