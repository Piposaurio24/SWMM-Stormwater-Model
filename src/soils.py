"""Find the study area's soils and their hydrologic groups (step 7).

    python src/soils.py

Asks the USDA's soil survey which map units lie under the city's sub-basins. Writes data/processed/soils.csv: each
unit's share of the area, and how much of its real soil (pavement and water left out) is in each hydrologic group.
"""

from __future__ import annotations

import geopandas as gpd
import pandas as pd
import requests

from shortlist import ROOT
from study_area import AREA

SERVER = "https://sdmdataaccess.sc.egov.usda.gov/Tabular/post.rest"
SOILS = ROOT / "data" / "processed" / "soils.csv"


def ask(query: str) -> pd.DataFrame:
    r = requests.post(SERVER, json={"query": query, "format": "JSON+COLUMNNAME"}, timeout=180)
    r.raise_for_status()
    head, *rows = r.json()["Table"]
    return pd.DataFrame(rows, columns=head)


def group_shares(parts: pd.DataFrame) -> pd.DataFrame:
    """Percent of each map unit's soil in groups A to D; a dual group such as C/D counts as its wetter half."""
    soil = parts.dropna(subset="hydgrp").assign(
        group=lambda p: p.hydgrp.str[-1], pct=lambda p: p.comppct_r.astype(float)
    )
    table = soil.pivot_table(index="mukey", columns="group", values="pct", aggfunc="sum", fill_value=0)
    return (100 * table.div(table.sum(axis=1), axis=0)).reindex(columns=list("ABCD"), fill_value=0)


def main() -> None:
    area = gpd.read_file(AREA, layer="boundary").to_crs(4326).union_all().simplify(2e-5)
    shape = f"geometry::STGeomFromText('{area.wkt}', 4326)"
    units = ask(
        f"SELECT p.mukey, m.musym, m.muname, SUM(p.mupolygongeo.STIntersection({shape}).STArea()) AS part "
        f"FROM mupolygon p JOIN mapunit m ON m.mukey = p.mukey WHERE p.mupolygongeo.STIntersects({shape}) = 1 "
        "GROUP BY p.mukey, m.musym, m.muname"
    ).set_index("mukey")
    part = units.pop("part").astype(float)
    units["area_pct"] = 100 * part / part.sum()
    keys = ",".join(f"'{k}'" for k in units.index)
    parts = ask(f"SELECT mukey, compname, comppct_r, hydgrp FROM component WHERE mukey IN ({keys})")
    units = units.join(group_shares(parts)).sort_values("area_pct", ascending=False)
    units.round(1).to_csv(SOILS, lineterminator="\n")
    print(units.round(1).to_string(index=False))
    known = units.dropna()
    share = known[list("ABCD")].mul(known.area_pct, axis=0).sum() / known.area_pct.sum()
    print("the area's soil by group:", ", ".join(f"{g} {v:.0f}%" for g, v in share.items()))


if __name__ == "__main__":
    main()
