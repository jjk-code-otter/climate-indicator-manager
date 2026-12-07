from climind.config.config import DATA_DIR
from climind.definitions import METADATA_DIR
from pathlib import Path
import os

import xarray as xa

# Script to convert a netcdf marine heat wave file to a GeoTIFF file and write it out.
project_dir = DATA_DIR / "ManagedData"
data_dir = project_dir / "data_to_send_to_wmo"

ds = xa.open_dataset(data_dir / "MHW_extreme_category_2026_P20260918.nc")

lats = ds.latitude.values
lons = ds.longitude.values
cats = ds.mhw_extreme_category.values

mhw = ds.mhw_extreme_category
mhw.rio.set_spatial_dims(x_dim="longitude", y_dim="latitude", inplace=True)
mhw.rio.write_crs("EPSG:4326", inplace=True)
mhw.rio.to_raster(data_dir / "test.tif")

print(ds)