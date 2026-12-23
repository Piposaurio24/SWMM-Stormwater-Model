"""Download the USGS 1 m terrain for the study area into data/raw/dem_1m.tif.

    python src/download_terrain.py

Reads only the study area's window of each tile (3DEP, Denver lidar of 2020), not the whole files. Needs
src/study_area.py to have run. Elevations are in metres (NAVD88), in UTM zone 13N.
"""

from __future__ import annotations

import geopandas as gpd
import numpy as np
import rasterio
from rasterio.merge import merge

from shortlist import RAW
from study_area import AREA

TILES = "https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/1m/Projects/CO_DRCOG_2020_B20/TIFF/"
NAMES = ["USGS_1M_13_x49y440_CO_DRCOG_2020_B20.tif", "USGS_1M_13_x49y441_CO_DRCOG_2020_B20.tif"]
DEM = RAW / "dem_1m.tif"
MARGIN = 100.0  # m


def main() -> None:
    if DEM.exists():
        print("terrain: already on disk")
        return
    boundary = gpd.read_file(AREA, layer="boundary")
    options = dict(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_TIMEOUT="60", GDAL_HTTP_MAX_RETRY="3")
    with rasterio.Env(**options):
        tiles = [rasterio.open(f"/vsicurl/{TILES}{name}") for name in NAMES]
        x0, y0, x1, y1 = boundary.to_crs(tiles[0].crs).total_bounds
        window = tuple(np.r_[np.floor([x0, y0]) - MARGIN, np.ceil([x1, y1]) + MARGIN])
        data, transform = merge(tiles, bounds=window)
        profile = tiles[0].profile
        for tile in tiles:
            tile.close()
    if (data == profile["nodata"]).any():
        raise RuntimeError("the two tiles do not cover the study area")
    profile.update(driver="GTiff", height=data.shape[1], width=data.shape[2], transform=transform, compress="deflate")
    RAW.mkdir(parents=True, exist_ok=True)
    with rasterio.open(DEM, "w", **profile) as out:
        out.write(data)
    print(f"terrain: {data.shape[2]} x {data.shape[1]} m, {data.min():.0f} to {data.max():.0f} m")


if __name__ == "__main__":
    main()
