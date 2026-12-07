#  Climate indicator manager - a package for managing and building climate indicator dashboards.
#  Copyright (c) 2023 John Kennedy
#
#  This program is free software: you can redistribute it and/or modify
#  it under the terms of the GNU General Public License as published by
#  the Free Software Foundation, either version 3 of the License, or
#  (at your option) any later version.
#
#  This program is distributed in the hope that it will be useful,
#  but WITHOUT ANY WARRANTY; without even the implied warranty of
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#  GNU General Public License for more details.
#
#  You should have received a copy of the GNU General Public License
#  along with this program.  If not, see <http://www.gnu.org/licenses/>.


import geopandas as gpd
import matplotlib.pyplot as plt
import cartopy.crs as ccrs
import cartopy.feature as cfeature
from shapely.ops import unary_union
import os

from climind.config.config import DATA_DIR, CLIMATOLOGY
from climind.definitions import METADATA_DIR

# --------------------------------------------------
# 1. Input files and colours
# --------------------------------------------------

shapefile = "regions.shp"

# One colour per region
colours = [    "#7599C3",
    "#C9E26C",
    "#41C0CA",
    "#7599C3",
    "#CCCCCC",
    "#F55F5C",
    "#F79A9A"
]

# --------------------------------------------------
# 2. Read shapefile
# --------------------------------------------------
project_dir = DATA_DIR / "ManagedData"
shape_dir = project_dir / "Shape_Files"

regions = gpd.read_file(shape_dir / 'Latin America and Caribbean' / 'Latin America and Caribbean.shp')
#regions = gpd.read_file(shape_dir / 'WMO_RAs.shp')


# --------------------------------------------------
# 1. Input files and colours
# --------------------------------------------------

output_dir = project_dir / "Figures"





FIG_WIDTH = 14
FIG_HEIGHT = 8

AXES_POSITION = [0.02, 0.05, 0.96, 0.90]

# --------------------------------------------------
# READ SHAPEFILE
# --------------------------------------------------

# --------------------------------------------------
# PROJECTIONS
# --------------------------------------------------

source_crs = "EPSG:4326"
target_crs = "EPSG:8857"

plot_crs = ccrs.EqualEarth()

# --------------------------------------------------
# READ SHAPEFILE
# --------------------------------------------------

gdf = regions

if gdf.crs is None:
    raise ValueError("Shapefile has no defined CRS.")

gdf = gdf.to_crs(source_crs)

# --------------------------------------------------
# LOAD NATURAL EARTH LAND
# --------------------------------------------------

land = gpd.read_file(
    "https://naturalearth.s3.amazonaws.com/110m_physical/ne_110m_land.zip"
)

land = land.to_crs(source_crs)

# Create one unified land mask
land_mask = unary_union(
    land.geometry.dropna()
)

# --------------------------------------------------
# CLIP REGIONS TO LAND
# --------------------------------------------------

gdf["geometry"] = gdf.geometry.intersection(land_mask)

gdf = gdf[
    gdf.geometry.notna() &
    ~gdf.geometry.is_empty
].copy()

# Reproject clipped regions
gdf = gdf.to_crs(target_crs)

# Reproject the exact same land dataset
land_projected = land.to_crs(target_crs)

# --------------------------------------------------
# PLOT EACH SHAPE
# --------------------------------------------------

for i, feature in gdf.iterrows():

    if feature.geometry is None or feature.geometry.is_empty:
        continue

    fig = plt.figure(
        figsize=(FIG_WIDTH, FIG_HEIGHT),
        dpi=300
    )

    ax = fig.add_axes(
        AXES_POSITION,
        projection=plot_crs
    )

    ax.set_global()

    # Plot land from the same dataset as the mask
    land_projected.plot(
        ax=ax,
        facecolor="whitesmoke",
        edgecolor="none",
        zorder=1
    )

    # Plot coastlines from the same land geometry
    land_projected.boundary.plot(
        ax=ax,
        color="black",
        linewidth=0.6,
        zorder=2
    )

    # Select region colour
    colour = colours[i % len(colours)]

    # Current region
    single_shape = gpd.GeoDataFrame(
        [feature],
        crs=target_crs
    )

    single_shape.plot(
        ax=ax,
        facecolor=colour,
        edgecolor="black",
        linewidth=1,
        alpha=0.7,
        zorder=3
    )

    ax.set_title(
        f"Shape {i + 1} of {len(gdf)}",
        fontsize=14,
        pad=10
    )

    # Save SVG with fixed dimensions
    output_file =        output_dir /        f"shape_{i + 1:04d}.svg"

    fig.savefig(
        output_file,
        format="svg",
        bbox_inches=None
    )

    plt.close(fig)

    print(f"Saved: {output_file}")

print("Finished exporting SVG files.")