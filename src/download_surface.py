"""Download the study area's paved surfaces, land use and inlets into data/raw/ (step 6).

    python src/download_surface.py

Takes only what lies near the study area; needs src/study_area.py to have run. The city's pavement layer has a
million records and will count them by location but not return them, so records are read by number and those
elsewhere dropped: allow a few minutes. Layers already on disk are skipped.
"""

from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor

import geopandas as gpd
import requests
import shapely
import shapely.geometry

from download_city import CRS, PAGE, SERVER, get
from shortlist import RAW
from study_area import AREA

LAYERS = {  # file name: (service, the only columns to keep)
    "impervious": ("ODC_UTIL_COMBINEDIMPERVIOUS_A", "IMPERVIOUS_TYPE,SOURCE_DATA"),
    "landuse": ("ODC_PLAN_EXISTINGLANDUSE2020_A", "CPD_LANDUSE"),  # the layer also names owners: not taken
    "inlets": ("ODC_UTIL_STMINLET_P", "assetid,ownedby,lifecyclestatus"),
}
MARGIN = 330.0  # ft, the terrain's margin


def post(url: str, **params) -> dict:
    """A POST query; a slow search can take minutes."""
    for attempt in range(4):
        try:
            r = requests.post(url, data={"f": "json", **params}, timeout=300)
            r.raise_for_status()
            data = r.json()
            if "error" in data:
                raise RuntimeError(f"{url}: {data['error']}")
            return data
        except (requests.RequestException, RuntimeError):
            if attempt == 3:
                raise
            time.sleep(5)
    raise AssertionError


def ringed_area(shape: shapely.Geometry) -> float:
    """Area by the direction the city draws each ring: outer rings clockwise, holes the other way."""
    rings = [r for part in getattr(shape, "geoms", [shape]) for r in (part.exterior, *part.interiors)]
    return sum(shapely.Polygon(r).area * (-1 if r.is_ccw else 1) for r in rings)


def restore_holes(shapes: gpd.GeoSeries) -> gpd.GeoSeries:
    """The server sends the holes of large polygons as solid pieces, which would pave every block a street encloses."""
    broken = ~shapes.is_valid
    return shapes.where(~broken, shapes[broken].make_valid().reindex(shapes.index))


def download(name: str) -> str:
    path = RAW / f"{name}.gpkg"
    if path.exists():
        return f"{name}: already on disk"
    service, fields = LAYERS[name]
    root = f"{SERVER}/{service}/FeatureServer"
    layer = f"{root}/{get(root)['layers'][0]['id']}"
    x0, y0, x1, y1 = gpd.read_file(AREA, layer="boundary").total_bounds
    box = dict(xmin=x0 - MARGIN, ymin=y0 - MARGIN, xmax=x1 + MARGIN, ymax=y1 + MARGIN)
    where = dict(geometry=json.dumps(box), geometryType="esriGeometryEnvelope", inSR=CRS)
    total = post(f"{layer}/query", where="1=1", returnCountOnly="true", **where)["count"]
    key = get(layer)["objectIdField"]
    near = shapely.box(*box.values())
    span = [dict(statisticType=k, onStatisticField=key, outStatisticFieldName=k) for k in ("min", "max")]
    found = post(f"{layer}/query", where="1=1", outStatistics=json.dumps(span), **where)["features"][0]["attributes"]

    def numbered(start: int) -> list:
        chosen = f"{key}>={start} AND {key}<{start + PAGE}"
        part = post(f"{layer}/query", where=chosen, outFields=fields, outSR=CRS, f="geojson")["features"]
        return [f for f in part if f["geometry"] and shapely.intersects(shapely.geometry.shape(f["geometry"]), near)]

    with ThreadPoolExecutor(6) as pool:
        features = [f for part in pool.map(numbered, range(found["min"], found["max"] + 1, PAGE)) for f in part]
    if len(features) != total:
        raise RuntimeError(f"{name}: got {len(features)} of {total} records")
    layer = gpd.GeoDataFrame.from_features(features, crs=CRS)
    if name != "inlets":  # the layer's own area field is no check: on a few shapes it leaves the holes in
        expected = layer.geometry.map(ringed_area)
        layer.geometry = restore_holes(layer.geometry)
        wrong = (layer.area - expected).abs() > 0.01 * expected + 1
        if wrong.any():
            raise RuntimeError(f"{name}: {wrong.sum()} shapes lost or gained area when their holes were restored")
    layer.to_file(path, driver="GPKG")
    return f"{name}: {total} records"


def main() -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(len(LAYERS)) as pool:
        for line in pool.map(download, LAYERS):
            print(line, flush=True)


if __name__ == "__main__":
    main()
