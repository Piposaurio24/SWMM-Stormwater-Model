"""Download Denver's citywide storm layers into data/raw/ as GeoPackages.

    python src/download_city.py

Used to choose the study area (step 2). Layers already on disk are skipped; delete a file to refresh it.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import geopandas as gpd
import requests

SERVER = "https://services1.arcgis.com/zdB7qR0BtYrg0Xpl/ArcGIS/rest/services"
RAW = Path(__file__).resolve().parent.parent / "data" / "raw"
CRS = 2877  # NAD83(HARN) / Colorado Central, US survey feet
PAGE = 2000
LAYERS = {  # file name: service
    "mains": "ODC_UTIL_STMMAIN_L",
    "manholes": "ODC_UTIL_STMMANHOLE_P",
    "outfalls": "ODC_UTIL_STMOUTFALL_P",
    "subbasins": "ODC_UTIL_STMCOLSYSSUBBASIN_A",
    "neighborhoods": "ODC_ADMN_NEIGHBORHOOD_A",
    "flooding": "SDMP_2019_Significant_Flooding_Locations_Public",
}


def get(url: str, **params) -> dict:
    for attempt in range(3):
        try:
            r = requests.get(url, params={"f": "json", **params}, timeout=60)
            r.raise_for_status()
            data = r.json()
            if "error" in data:
                raise RuntimeError(f"{url}: {data['error']}")
            return data
        except (requests.RequestException, RuntimeError):
            if attempt == 2:
                raise
    raise AssertionError


def download(name: str, service: str) -> str:
    path = RAW / f"{name}.gpkg"
    if path.exists():
        return f"{name}: already on disk"
    root = f"{SERVER}/{service}/FeatureServer"
    layer = f"{root}/{get(root)['layers'][0]['id']}"
    key = get(layer)["objectIdField"]
    total = get(f"{layer}/query", where="1=1", returnCountOnly="true")["count"]

    def page(offset: int) -> list:
        query = dict(where="1=1", outFields="*", outSR=CRS, orderByFields=key, resultOffset=offset)
        return get(f"{layer}/query", **query, resultRecordCount=PAGE, f="geojson")["features"]

    with ThreadPoolExecutor(4) as pool:
        features = [f for part in pool.map(page, range(0, total, PAGE)) for f in part]
    if len(features) != total:
        raise RuntimeError(f"{name}: got {len(features)} of {total} records")
    gdf = gpd.GeoDataFrame.from_features(features, crs=CRS)
    gdf.to_file(path, driver="GPKG")
    return f"{name}: {total} records"


def main() -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    for name, service in LAYERS.items():
        print(download(name, service), flush=True)


if __name__ == "__main__":
    main()
