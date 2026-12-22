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

from pathlib import Path
import os
import matplotlib.pyplot as plt
import seaborn as sns
import numpy as np

import climind.data_manager.processing as dm
import climind.plotters.plot_types as pt
import climind.stats.utils as utils

from climind.data_types.timeseries import make_combined_series

from climind.config.config import DATA_DIR
from climind.definitions import METADATA_DIR


def stripe(ax, time, data, time_start, time_end):

    ax.plot(time, data)



final_year = 2026

project_dir = DATA_DIR / "ManagedData"
ROOT_DIR = Path(os.path.dirname(os.path.abspath(__file__)))
METADATA_DIR = (ROOT_DIR / "..").resolve() / "climind" / "metadata_files"
metadata_dir = METADATA_DIR

data_dir = project_dir / "Data"
fdata_dir = project_dir / "Formatted_Data"
figure_dir = project_dir / 'Figures'

archive = dm.DataArchive.from_directory(metadata_dir)

tas_archive = archive.select(
    {
        'variable': 'tas', 'type': 'timeseries', 'time_resolution': 'monthly', 'origin': 'obs',
        'name': ["NOAA v61", "GISTEMP", "ERA5", "JRA-3Q", "Berkeley Earth Hires", "HadCRUT5", "DCENT_I", "CMA_GMST", "CMST v3"]
    }
)
all_tas_datasets = tas_archive.read_datasets(data_dir)
tas_annual = []
for ds in all_tas_datasets:
    ds.rebaseline(1981, 2010)
    annual = ds#.make_annual()
    annual.add_offset(0.69)
    annual.manually_set_baseline(1850, 1900)
    annual.select_year_range(1980, final_year)
    tas_annual.append(annual)

# ohc_archive = archive.select(
#     {
#         "type": "timeseries", "variable": "ohc2k", "time_resolution": "annual", "name": ["Cheng TEMP", "Miniere", "Copernicus_OHC", "GCOS2k TEMP"]
#     }
# )
# ohc_annual = ohc_archive.read_datasets(data_dir)
# for ds in ohc_annual:
#     ds.rebaseline(2005, 2020)
#     #ds.add_year(2022, 96.74878325523227, 8.430242333320507)
#
#
# sealevel_archive = archive.select(
#     {
#         'variable': 'sealevel', 'type': 'timeseries', 'name': ["AVISO ftp", "CMEMS sea level", "Colorado", "NASA Sealevel new"]
#     }
# )
# sealevel_annual = sealevel_archive.read_datasets(data_dir)
# for ds in sealevel_annual:
#     ds.rebaseline(1999, 2025)
#     ds.select_year_range(1993,2023)

ghg_archive = archive.select(
    {
        'variable': 'co2', 'type': 'timeseries', 'time_resolution': 'monthly',
        'name': 'WDCGG'
    }
)
ghg_annual = ghg_archive.read_datasets(data_dir)


# seaice_archive = archive.select(
#     {
#         'variable': 'arctic_ice', 'type': 'timeseries', 'time_resolution': 'monthly'
#     }
# )
# seaice_data = seaice_archive.read_datasets(data_dir)
# seaice_annual = []
# for ds in seaice_data:
#     ds.rebaseline(1981, 2010)
#     annual = ds.make_annual_by_selecting_month(9)
#     seaice_annual.append(annual)
#
# seaicesh_archive = archive.select(
#     {
#         'variable': 'antarctic_ice', 'type': 'timeseries', 'time_resolution': 'monthly'
#     }
# )
# seaicesh_data = seaicesh_archive.read_datasets(data_dir)
# seaicesh_annual = []
# for ds in seaicesh_data:
#     ds.rebaseline(1981, 2010)
#     annual = ds.make_annual_by_selecting_month(9)
#     seaicesh_annual.append(annual)
#
# glacier_archive = archive.select(
#     {
#         'variable': 'glacier', 'type': 'timeseries', 'time_resolution': 'annual'
#     }
# )
# glacier_annual = glacier_archive.read_datasets(data_dir)

nino12_archive = archive.select(
    {
        'variable': 'nino12', 'type': 'timeseries', 'time_resolution': 'monthly'
    }
)
nino12_annual = nino12_archive.read_datasets(data_dir)

rnino12_archive = archive.select(
    {
        'variable': 'rnino12', 'type': 'timeseries', 'time_resolution': 'monthly'
    }
)
rnino12_annual = rnino12_archive.read_datasets(data_dir)

nino3_archive = archive.select(
    {
        'variable': 'nino3', 'type': 'timeseries', 'time_resolution': 'monthly'
    }
)
nino3_annual = nino3_archive.read_datasets(data_dir)

rnino3_archive = archive.select(
    {
        'variable': 'rnino3', 'type': 'timeseries', 'time_resolution': 'monthly'
    }
)
rnino3_annual = rnino3_archive.read_datasets(data_dir)

nino34_archive = archive.select(
    {
        'variable': 'nino34', 'type': 'timeseries', 'time_resolution': 'monthly', 'display_name': 'NOAA CPC OISST v2.1'
    }
)
nino34_annual = nino34_archive.read_datasets(data_dir)

rnino34_archive = archive.select(
    {
        'variable': 'rnino34', 'type': 'timeseries', 'time_resolution': 'monthly', 'display_name': 'NOAA CPC OISST v2.1'
    }
)
rnino34_annual = rnino34_archive.read_datasets(data_dir)

nino4_archive = archive.select(
    {
        'variable': 'nino4', 'type': 'timeseries', 'time_resolution': 'monthly'
    }
)
nino4_annual = nino4_archive.read_datasets(data_dir)

rnino4_archive = archive.select(
    {
        'variable': 'rnino4', 'type': 'timeseries', 'time_resolution': 'monthly'
    }
)
rnino4_annual = rnino4_archive.read_datasets(data_dir)



# PLOT
STANDARD_PARAMETER_SET = {
    'axes.axisbelow': False,
    'axes.labelsize': 10,
    'xtick.labelsize': 10,
    'ytick.labelsize': 10,
    'axes.edgecolor': 'lightgrey',
    'axes.facecolor': 'None',

    'axes.grid.axis': 'y',
    'grid.color': 'lightgrey',
    'grid.alpha': 0.5,

    'axes.labelcolor': 'dimgrey',

    'axes.spines.left': False,
    'axes.spines.right': False,
    'axes.spines.top': False,

    'figure.facecolor': 'white',
    'lines.solid_capstyle': 'round',
    'patch.edgecolor': 'w',
    'patch.force_edgecolor': True,
    'text.color': 'dimgrey',

    'xtick.bottom': False,
    'xtick.color': 'dimgrey',
    'xtick.direction': 'out',
    'xtick.top': False,
    'xtick.labelbottom': True,

    'ytick.major.width': 0.4,
    'ytick.color': 'dimgrey',
    'ytick.direction': 'out',
    'ytick.left': False,
    'ytick.right': False
}

sns.set(font='Franklin Gothic Book', rc=STANDARD_PARAMETER_SET)

fig, axs = plt.subplots(6, 1, sharex=True)
fig.set_size_inches(8, 8*1.414)

for ds in ghg_annual:
    axs[0].plot(ds.get_year_axis(), ds.df['data'], color='C0', zorder=99, linewidth=1)
axs[0].set_yticks(np.arange(330, 450, 20))
axs[0].tick_params(labelbottom=False, length=0)
axs[0].set_title('Carbon Dioxide (ppm)', loc='left')

for ds in tas_annual:
    axs[1].plot(ds.get_year_axis(), ds.df['data'], color='C0', zorder=99, linewidth=0.5)
axs[1].set_yticks(np.arange(0.0, 2.1, 0.5))
axs[1].set_title('Global Temperature Change ($\!^\circ\!$C)', loc='left')

for ds in nino12_annual:
    axs[2].plot(ds.get_year_axis(), ds.df['data'], color='C0', zorder=99, linewidth=1)
for ds in rnino12_annual:
    axs[2].plot(ds.get_year_axis(), ds.df['data'], color='#7d5525', zorder=79, linestyle='--', linewidth=1)
axs[2].set_yticks(np.arange(-2.0, 7.1, 2.0))
axs[2].set_title('Nino 1+2 ($\!^\circ\!$C)', loc='left')

for ds in nino3_annual:
    axs[3].plot(ds.get_year_axis(), ds.df['data'], color='C0', zorder=99, linewidth=1)
for ds in rnino3_annual:
    axs[3].plot(ds.get_year_axis(), ds.df['data'], color='#7d5525', zorder=79, linestyle='--', linewidth=1)
axs[3].set_yticks(np.arange(-2.0, 7.1, 2.0))
axs[3].set_title('Nino 3 ($\!^\circ\!$C)', loc='left')

for ds in nino34_annual:
    axs[4].plot(ds.get_year_axis(), ds.df['data'], color='C0', zorder=99, linewidth=1)
for ds in rnino34_annual:
    axs[4].plot(ds.get_year_axis(), ds.df['data'], color='#7d5525', zorder=79, linestyle='--', linewidth=1)
axs[4].set_yticks(np.arange(-2.0, 7.1, 2.0))
axs[4].set_title('Nino 3.4 ($\!^\circ\!$C)', loc='left')

for ds in nino4_annual:
    axs[5].plot(ds.get_year_axis(), ds.df['data'], color='C0', zorder=99, linewidth=1)
for ds in rnino4_annual:
    axs[5].plot(ds.get_year_axis(), ds.df['data'], color='#7d5525', zorder=79, linestyle='--', linewidth=1)
axs[5].set_yticks(np.arange(-2.0, 7.1, 2.0))
axs[5].set_title('Nino 4 ($\!^\circ\!$C)', loc='left')

for i in range(6):
    axs[i].plot([1983, 1983], axs[i].get_ylim(), linewidth=0.5, color='lightgrey', zorder=19)
    axs[i].plot([1998, 1998], axs[i].get_ylim(), linewidth=0.5, color='lightgrey', zorder=19)
    axs[i].plot([2016, 2016], axs[i].get_ylim(), linewidth=0.5, color='lightgrey', zorder=19)
    axs[i].plot([2027, 2027], axs[i].get_ylim(), linewidth=0.5, color='lightgrey', zorder=19)
    #axs[5].set_ylim(-2.0, 6.0)

for i in range(5):
    axs[i].set_xticks([])
axs[5].set_xticks(np.arange(1980, 2027, 5))


plt.subplots_adjust(hspace=0.1)

sns.despine(right=True, top=True, left=True, bottom=True)

plt.savefig(figure_dir / "multi_indicator_all.png", dpi=300)
plt.savefig(figure_dir / "multi_indicator_all.svg", dpi=300)
plt.savefig(figure_dir / "multi_indicator_all.pdf", dpi=300)
plt.close()

