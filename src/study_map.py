"""Draw the study area map, docs/figures/study_area.png (Checkpoint 1).

python src/study_map.py
"""

from __future__ import annotations

import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from network_checks import FIXES
from shortlist import ROOT
from study_area import AREA, OUTFALL

MAP = ROOT / "docs" / "figures" / "study_area.png"


def main() -> None:
    pipes, every, boundary = (gpd.read_file(AREA, layer=n) for n in ("pipes", "all_pipes", "boundary"))
    fixed = pipes.assetid.isin(pd.read_csv(FIXES).record)
    starts = {n: g.coords[0][:2] for n, g in zip(every.upstream_nodeid, every.geometry, strict=True)}
    inlets = np.array([p for n, p in starts.items() if n.endswith("STIL")])
    end = every.geometry[every.downstream_nodeid == OUTFALL].iloc[0].coords[-1]

    fig, ax = plt.subplots(figsize=(10, 6.4), dpi=200)
    boundary.dissolve().plot(ax=ax, color="#f3f7fd", ec="#666666", lw=1.2, ls="--")
    boundary.boundary.plot(ax=ax, color="#c9d6e6", lw=0.6)
    every.plot(ax=ax, color="#a9b4c0", lw=0.7, label="Smaller or private pipe, not modelled")
    for low, high, width in ((0, 24, 1.2), (24, 40, 2.2), (40, 999, 3.4)):
        part = pipes[(pipes.height.fillna(18) >= low) & (pipes.height.fillna(18) < high)]
        part.plot(ax=ax, color="#257de0", lw=width, label="Modelled pipe (thicker is larger)" if low == 24 else None)
    pipes[fixed].plot(ax=ax, color="#c4472b", lw=2.6, label="Modelled pipe with a corrected value")
    ax.plot(*inlets.T, "o", color="#191919", ms=1.7, ls="", label="Inlet")
    ax.plot(*end[:2], "^", color="#191919", ms=11, ls="", label="Outfall to the South Platte River")
    x0, y0, x1, y1 = boundary.total_bounds
    ax.plot([x0, x0 + 1000], [y0 + 150] * 2, color="#191919", lw=2.5)
    ax.text(x0 + 500, y0 + 220, "1,000 ft", fontsize=8.5, ha="center")
    arrow = {"arrowstyle": "-|>", "color": "#191919"}
    ax.annotate("N", (x1 - 150, y1), (x1 - 150, y1 - 600), fontsize=11, ha="center", va="top", arrowprops=arrow)
    ax.legend(fontsize=8.5, frameon=False, loc="lower left", bbox_to_anchor=(0, 0.08))
    ax.set(aspect="equal", xlabel="", ylabel="")
    ax.axis("off")
    fig.tight_layout()
    fig.savefig(MAP)
    plt.close(fig)


if __name__ == "__main__":
    main()
