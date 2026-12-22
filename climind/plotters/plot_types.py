#  Climate indicator manager - a package for managing and building climate indicator dashboards.
#  Copyright (c) 2022 John Kennedy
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
import copy
import shutil
from pathlib import Path
from datetime import datetime, date

import cartopy.crs as ccrs
import xarray
from cartopy.util import add_cyclic_point
import matplotlib.pyplot as plt
import matplotlib.patches as patches
from matplotlib.colors import BoundaryNorm
from matplotlib.transforms import Bbox
from matplotlib.colors import BoundaryNorm, ListedColormap
import seaborn as sns
import numpy as np
from typing import List, Union, Tuple
import datawrapper as dw

from climind.data_types.timeseries import (
    TimeSeriesMonthly,
    TimeSeriesAnnual,
    TimeSeriesIrregular,
    get_list_of_unique_variables,
    superset_dataset_list,
    AveragesCollection,
    get_start_and_end_year,
    equalise_datasets
)
from climind.data_types.grid import GridMonthly, GridAnnual, process_datasets
from climind.plotters.plot_utils import calculate_trends, calculate_ranks, calculate_values, set_lo_hi_ticks, \
    caption_builder, map_caption_builder, get_first_and_last_years
from climind.stats.paragraphs import get_last_month
from matplotlib.patches import Polygon
import matplotlib.dates as mdates

FANCY_UNITS = {
    "degC": r"$\!^\circ\!$C",
    "zJ": "ZJ",
    "millionkm2": "million km$^2$",
    "ph": "pH",
    "mwe": "metres water equivalent",
    "wm2": "Wm$^{-2}$",
    "aod": "Aerosol Optical Depth",
    "Gt": "Gigatonnes",
}

STANDARD_PARAMETER_SET = {
    'axes.axisbelow': False,
    'axes.labelsize': 23,
    'xtick.labelsize': 23,
    'ytick.labelsize': 23,
    'axes.edgecolor': 'dimgrey',
    'axes.facecolor': 'None',

    'axes.grid.axis': 'y',
    'grid.color': 'lightgrey',
    'grid.alpha': 0.5,

    'axes.labelcolor': 'dimgrey',
    'axes.labelpad': 4,

    'axes.spines.left': False,
    'axes.spines.right': False,
    'axes.spines.top': False,

    'figure.facecolor': 'white',
    'lines.solid_capstyle': 'round',
    'patch.edgecolor': 'w',
    'patch.force_edgecolor': True,
    'text.color': 'dimgrey',

    'xtick.bottom': True,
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

DARK_PARAMETER_SET = {
    'axes.axisbelow': False,
    'axes.labelsize': 23,
    'xtick.labelsize': 23,
    'ytick.labelsize': 23,
    'axes.edgecolor': 'lightgrey',
    'axes.facecolor': 'None',

    'axes.grid.axis': 'y',
    'grid.color': '#696969',
    'grid.alpha': 0.5,

    'axes.labelcolor': 'dimgrey',

    'axes.spines.left': False,
    'axes.spines.right': False,
    'axes.spines.top': False,

    'figure.facecolor': '#000000',
    'lines.solid_capstyle': 'round',
    'patch.edgecolor': 'w',
    'patch.force_edgecolor': True,
    'text.color': '#d3d3d3',

    'xtick.bottom': True,
    'xtick.color': '#d3d3d3',
    'xtick.direction': 'out',
    'xtick.top': False,
    'xtick.labelbottom': True,

    'ytick.major.width': 0.4,
    'ytick.color': '#d3d3d3',
    'ytick.direction': 'out',
    'ytick.left': False,
    'ytick.right': False
}


def accumulate(in_array):
    """
    Calculate the accumulated mean for an array so that the nth value is
    the mean of the first n values in the input array.

    Parameters
    ----------
    in_array

    Returns
    -------

    """
    n_months = len(in_array)
    accumulator = np.zeros(n_months)
    for i in range(n_months):
        accumulator[i] = np.mean(in_array[0:i + 1])
    return accumulator


def equivalence(key):
    lookup = {
        'tas': 'Globe (land and ocean)',
        'wmo_ra_1': 'Africa',
        'wmo_ra_2': 'Asia',
        'wmo_ra_3': 'South America',
        'wmo_ra_4': 'North America',
        'wmo_ra_5': 'Southwest Pacific',
        'wmo_ra_6': 'Europe',

        'africa_subregion_1': 'North Africa',
        'africa_subregion_2': 'West Africa',
        'africa_subregion_3': 'Central Africa',
        'africa_subregion_4': 'Eastern Africa',
        'africa_subregion_5': 'Southern Africa',
        'africa_subregion_6': 'Indian Ocean',

        'lac_subregion_1': 'South America',
        'lac_subregion_2': 'Mexico and Central America',
        'lac_subregion_3': 'Caribbean',
        'lac_subregion_4': 'Mexico',
        'lac_subregion_5': 'Central America',
        'lac_subregion_6': 'Latin America and Caribbean',

        'arab_subregion_1': 'League of Arab States',
        'arab_subregion_2': 'North Africa LAS',
        'arab_subregion_3': 'East Africa LAS',
        'arab_subregion_4': 'Arabian Peninsula LAS',
        'arab_subregion_5': 'Near East LAS'
    }
    return lookup[key]


def add_data_sets(axis, all_datasets: List[Union[TimeSeriesAnnual, TimeSeriesMonthly, TimeSeriesIrregular]],
                  dark: bool = False, marker=False, wmo=False, uncertainty=True, subrange=None, dot_year=None) -> List[
    int]:
    """
    Given a list of data sets, plot each one on the provided axis.

    Parameters
    ----------
    axis: Matplotlib axis
        Set of Matplotlib axes for plotting on
    all_datasets: List[Union[TimeSeriesAnnual, TimeSeriesMonthly, TimeSeriesIrregular]]
        list of data sets to be plotted on the axes
    dark: bool
        Set to True to plot in the dark style (charcoal background, light coloured lines)

    Returns
    -------
    List[int]
        List of the zorder of the plotted data sets
    """
    alphal = 1.0
    if len(all_datasets) > 1:
        alphal = 0.66

    zords = []
    for i, ds in enumerate(all_datasets):
        col = ds.metadata['colour']
        if col == 'dimgrey' and dark:
            col = '#eeeeee'
        if wmo:
            wmo_standard_colors = [
                "#204e96",  # Main blue
                "#f5a729", "#7ab64a", "#23abd1",  # Secondary colours
                "#008F90", "#00AE4D", "#869519", "#98411E", "#A18972",  # Additional colours (natural shades)
                "#000000", "#000000", "#000000", "#000000", "#000000", "#000000"
            ]
            # wmo_standard_colors[0] = "#fcb679"  # JK Orange

            col = wmo_standard_colors[i]
        zord = ds.metadata['zpos']
        if wmo:
            zord = 100 - i
        zords.append(zord)

        x_values = ds.get_year_axis()
        date_range = ds.get_string_date_range()

        linewidth = 3
        label = f"{ds.metadata['display_name']} ({date_range})"
        if len(x_values) > 180:
            linewidth = 1.5
        if wmo:
            linewidth = 1
            if isinstance(ds, TimeSeriesMonthly):
                lyear, lmonth = get_last_month(ds.metadata['last_month'])
                label = f"{ds.metadata['display_name']} ({date_range}.{lmonth:02d})"
            elif isinstance(ds, TimeSeriesAnnual):
                fyear, lyear = ds.get_first_and_last_year()
                label = f"{ds.metadata['display_name']} ({fyear:04d}-{lyear:04d})"
            else:
                label = f"{ds.metadata['display_name']}"

        if wmo and (ds.metadata['variable'] in ['tas', 'sst6060', 'lsat']):
            lyear, lmonth = get_last_month(ds.metadata['last_month'])
            label = f"{ds.metadata['display_name']}" # ({date_range}.{lmonth:02d})"

        if wmo and (ds.metadata['variable'] in ['sealevel']):
            label = f"{ds.metadata['display_name']} ({date_range})"

        if marker:
            axis.plot(x_values, ds.df['data'], label=label, color=col, zorder=zord, linewidth=linewidth, marker='o',
                      alpha=alphal)
        elif dot_year is not None:
            selection = x_values < dot_year
            selection2 = x_values >= dot_year
            axis.plot(x_values[selection], ds.df['data'][selection], label=label, color=col, zorder=zord,
                      linewidth=linewidth, alpha=alphal)
            axis.plot(x_values[selection2], ds.df['data'][selection2], label=None, color=col, zorder=zord,
                      linewidth=linewidth, marker='o', alpha=alphal)
        elif subrange is not None:
            axis.plot(x_values, ds.df['data'], label=None, color=None, zorder=zord, linewidth=None, alpha=alphal)
            selection = ((x_values >= subrange[0]) & (x_values <= subrange[1]))
            if np.count_nonzero(selection) > 0:
                axis.plot(x_values[selection], ds.df['data'][selection], label=label, color=col, zorder=zord,
                          linewidth=linewidth, alpha=alphal)
            else:
                zords = zords[:-1]
        else:
            axis.plot(x_values, ds.df['data'], label=label, color=col, zorder=zord, linewidth=linewidth, alpha=alphal)

        if 'uncertainty' in ds.df.columns and uncertainty:
            if dot_year is not None:
                selection = x_values < dot_year
                selection2 = x_values >= dot_year
                axis.fill_between(
                    x_values[selection],
                    ds.df['data'][selection] + ds.df['uncertainty'][selection],
                    ds.df['data'][selection] - ds.df['uncertainty'][selection],
                    color=col, alpha=0.25, linewidth=0.0
                )
                plt.plot(
                    [
                        x_values[selection2], x_values[selection2]
                    ],
                    [
                        ds.df['data'][selection2] + ds.df['uncertainty'][selection2],
                        ds.df['data'][selection2] - ds.df['uncertainty'][selection2]
                    ],
                    color=col, marker='_'
                )
            else:
                axis.fill_between(
                    x_values,
                    ds.df['data'] + ds.df['uncertainty'],
                    ds.df['data'] - ds.df['uncertainty'],
                    color=col, alpha=0.25, linewidth=0.0
                )

    return zords


def get_levels_and_palette(variable: str):
    if variable == 'tas_mean':
        wmo_cols = ['#13055e', '#2a0ad9', '#264dff', '#3fa0ff', '#72daff', '#aaf7ff', '#e0ffff',
                    '#ffffbf', '#fee098', '#ffad73', '#f76e5e', '#d82632', '#a50022', '#47000f']
        wmo_levels = [-5, -3, -2, -1, -0.5, -0.25, 0, 0.25, 0.5, 1, 2, 3, 5]
    elif variable == 'pre':
        wmo_cols = ['#543005', '#8c510a', '#bf812d', '#dfc27d', '#f6e8c3', '#f5f5f5',
                    '#c7eae5', '#80cdc1', '#35978f', '#01665e', '#003c30']
        wmo_levels = [-110, -90, -70, -50, -30, -10, 10, 30, 50, 70, 90, 110]
    elif variable == 'pastel':
        wmo_cols = ['#fa5332', '#fc6749', '#fc785d', '#ff917a', '#ffa694', '#ffc4b8', '#ffdfd9',
                    '#d9dfff', '#b8c4ff', '#94a6ff', '#7a91ff', '#5d78fc', '#4967fc', '#2254fa']
        wmo_cols = ['#fa5332', '#fc8d2b', '#fcb36a', '#ffd17a', '#ffe494', '#fff6b8', '#feffd9',
                    '#d9fcff', '#b8ecff', '#94d2ff', '#7abfff', '#5d97fc', '#497ffc', '#2254fa']
        wmo_cols.reverse()
        wmo_levels = [-5, -3, -2, -1, -0.5, -0.25, 0, 0.25, 0.5, 1, 2, 3, 5]
    else:
        wmo_cols = ['#2a0ad9', '#264dff', '#3fa0ff', '#72daff', '#aaf7ff', '#e0ffff',
                    '#ffffbf', '#fee098', '#ffad73', '#f76e5e', '#d82632', '#a50022']
        wmo_levels = [-5, -3, -2, -1, -0.5, -0.25, 0, 0.25, 0.5, 1, 2, 3, 5]

    return wmo_levels, wmo_cols


def add_labels(axis, dataset: Union[TimeSeriesAnnual, TimeSeriesMonthly, TimeSeriesIrregular]) -> str:
    """
    Add labels to the x and y axes

    Parameters
    ----------
    axis: Matplotlib axis
        set of matplotlib axes
    dataset: Union[TimeSeriesAnnual, TimeSeriesMonthly, TimeSeriesIrregular]
        Data set which will be used to specify the units on the y axis
    Returns
    -------
    str
        Units of the y-axis
    """
    plot_units = dataset.metadata['units']
    if plot_units in FANCY_UNITS:
        plot_units = FANCY_UNITS[plot_units]
    axis.set_xlabel('Year')
    axis.set_ylabel(plot_units, rotation=90, labelpad=10)
    return plot_units


def set_yaxis(axis, dataset: Union[TimeSeriesAnnual, TimeSeriesMonthly, TimeSeriesIrregular]) -> Tuple[
    float, float, np.ndarray]:
    """
    Work out the extents of the y axis and the tick values

    Parameters
    ----------
    axis: Matplotlib axis
        Matplotlib axis
    dataset: Union[TimeSeriesAnnual, TimeSeriesMonthly, TimeSeriesIrregular]
        Time series which contains one of the datasets being plotted

    Returns
    -------
    Tuple[float, float, np.ndarray]
        The lowest and highest points on the y axis and an array of tick values for the major ticks on the y axis.
    """
    ylims = axis.get_ylim()
    ylo, yhi, yticks = set_lo_hi_ticks(ylims, 0.2)
    if len(yticks) > 10:
        ylo, yhi, yticks = set_lo_hi_ticks(ylims, 0.5)
    if len(yticks) > 10:
        ylo, yhi, yticks = set_lo_hi_ticks(ylims, 1.0)

    if dataset.metadata['variable'] in ['aod']:
        ylo, yhi, yticks = set_lo_hi_ticks(ylims, 0.05)

    if dataset.metadata['variable'] in ['solar']:
        ylo, yhi, yticks = set_lo_hi_ticks([1364, 1367], 0.5)

    if dataset.metadata['variable'] in ['glacier', 'n2o', 'ch4rate', 'ozone_hole', 'max_ozone_hole', 'ocean_mass']:
        ylo, yhi, yticks = set_lo_hi_ticks(ylims, 5.0)
        if dataset.metadata['units'] == 'Gt':
            ylo, yhi, yticks = set_lo_hi_ticks(ylims, 1000.0)

    if dataset.metadata['variable'] in ['ohc', 'ohc2k', 'ch4', 'ozone_minimum', 'min_ozone_minimum']:
        ylo, yhi, yticks = set_lo_hi_ticks(ylims, 50.0)

    if dataset.metadata['variable'] == 'ph':
        ylo, yhi, yticks = set_lo_hi_ticks(ylims, 0.01)

    if dataset.metadata['variable'] in ['co2']:
        ylo, yhi, yticks = set_lo_hi_ticks(ylims, 20.)

    if dataset.metadata['variable'] in ['sealevel', 'mhw', 'mcs']:
        ylo, yhi, yticks = set_lo_hi_ticks(ylims, 10.)

    if dataset.metadata['variable'] in ['greenland', 'antarctica']:
        ylo, yhi, yticks = set_lo_hi_ticks(ylims, 1000.)

    return ylo, yhi, yticks


def set_xaxis(axis) -> Tuple[float, float, np.ndarray]:
    """
    Work out the extents of the x axis and the tick values

    Parameters
    ----------
    axis: Matplotlib axis
        The axis on which everything is being plotted

    Returns
    -------
    Tuple[float, float, np.ndarray]
        The lowest and highest points on the y axis and an array of tick values for the major ticks on the y axis.
    """
    xlims = axis.get_xlim()
    xlo, xhi, xticks = set_lo_hi_ticks(xlims, 20.)
    if len(xticks) < 5:
        xlo, xhi, xticks = set_lo_hi_ticks(xlims, 10.)
    if len(xticks) < 4:
        xlo, xhi, xticks = set_lo_hi_ticks(xlims, 5.)
    if len(xticks) < 4:
        xlo, xhi, xticks = set_lo_hi_ticks(xlims, 1.)

    if len(xticks) > 50:
        xlo, xhi, xticks = set_lo_hi_ticks(xlims, 200.)

    return xlo, xhi, xticks


def after_plot(zords: List[int], all_datasets: List[Union[TimeSeriesAnnual, TimeSeriesMonthly, TimeSeriesIrregular]],
               title: str, legend=True, created=True) -> None:
    """
    Add fancy stuff to the plots after all the data lines have been plotted.

    Parameters
    ----------
    zords: List[int]
        List of the zorders of the data sets
    ds: Union[TimeSeriesAnnual, TimeSeriesMonthly, TimeSeriesIrregular]
        Example dataset of the datasets plotted, used to determine where to plot the legend and the
        climatology period
    title: str
        Title for the plot

    Returns
    -------
    None
    """
    ds = all_datasets[-1]

    plt.tick_params(
        axis='y',  # changes apply to the x-axis
        which='both',  # both major and minor ticks are affected
        left=False,  # ticks along the bottom edge are off
        right=False,  # ticks along the top edge are off
        labelright=False)

    if legend:
        plt.legend()
        # get handles and labels
        handles, labels = plt.gca().get_legend_handles_labels()
        # specify order of items in legend
        order = np.flip(np.argsort(zords))
        # add legend to plot
        loc = "upper left"
        bbox_to_anchor = (0.02, 0.96)
        if ds.metadata['variable'] in ['greenland', 'antarctica', 'mcs', 'arctic_ice', 'ph', 'glacier']:
            loc = "upper right"
            bbox_to_anchor = (0.96, 0.96)
        if ds.metadata['variable'] in ['eei']:
            loc = "lower right"
            bbox_to_anchor = (0.96, 0.06)
        ncol = 1
        if len(handles) > 6:
            ncol = 2
        leg = plt.legend([handles[idx] for idx in order], [labels[idx] for idx in order],
                         frameon=False, prop={'size': 20}, labelcolor='linecolor',
                         handlelength=0, handletextpad=0.0, loc=loc, bbox_to_anchor=bbox_to_anchor,
                         ncol=ncol, title='Datasets', title_fontsize=20, alignment='left')
        for line in leg.get_lines():
            line.set_linewidth(3.0)
        for item in leg.legend_handles:
            item.set_visible(False)

    ylim = plt.gca().get_ylim()
    yloc = ylim[1] + 0.015 * (ylim[1] - ylim[0])

    # Add second y axis (sort of) to Gt graphs
    if ds.metadata['units'] == 'Gt':
        plt.gca().get_legend().remove()
        xlim = plt.gca().get_xlim()
        plt.text(xlim[1], 0, "0 mm", horizontalalignment='left', verticalalignment='center', fontsize=23)
        plt.text(xlim[1], -3620, "10 mm", horizontalalignment='left', verticalalignment='center', fontsize=23)
        plt.text(xlim[1], -3620 * 2, "20 mm", horizontalalignment='left', verticalalignment='center', fontsize=23)
        plt.text(xlim[1], -3620 * 3, "30 mm", horizontalalignment='left', verticalalignment='center', fontsize=23)

        plt.text(2023, -3620 / 2, "3620 Gigatonnes of\nof ice loss is equivalent\nto 10mm of sea level rise",
                 horizontalalignment='right', verticalalignment='center', fontsize=23)
        plt.plot([2024.5, 2023.5, 2023.5, 2024.5], [0, 0, -3620, -3620], color='dimgrey', linewidth=2)

    if ds.metadata['actual']:
        subtitle = ''
    else:
        if ds.metadata['climatology_start'] == ds.metadata['climatology_end']:
            subtitle = f"Change since {ds.metadata['climatology_start']}"
        else:
            subtitle = f"Difference from {ds.metadata['climatology_start']}-" \
                       f"{ds.metadata['climatology_end']} average"

    if created:
        current_time = f"Created: {datetime.today()}"
        plt.gcf().text(.90, .012, current_time[0:28], ha='right',
                       bbox={'facecolor': 'w', 'edgecolor': None})

    first_year, last_year = get_start_and_end_year(all_datasets)

    full_title = f'{title} {first_year}-{last_year}'
    if len(full_title) > 53:
        full_title = f'{title}'

    plt.text(plt.gca().get_xlim()[0], yloc, subtitle, fontdict={'fontsize': 25})
    plt.gca().set_title(full_title, pad=37, fontdict={'font': 'Franklin Gothic Medium', 'fontsize': 40}, loc='left',
                        color='black')


# time series
def dark_plot(out_dir: Path, all_datasets: List[Union[TimeSeriesAnnual, TimeSeriesMonthly, TimeSeriesIrregular]],
              image_filename: str,
              title: str) -> str:
    """
    Plot the data sets in the dark style - charcoal background with light coloured lines. Tron like.

    Parameters
    ----------
    out_dir: Path
        Directory to which the plot will be written
    all_datasets: List[Union[TimeSeriesAnnual, TimeSeriesMonthly, TimeSeriesIrregular]]
        List of datasets to be plotted
    image_filename: str
        Name for the file to be written. Should end with .png
    title: str
        Title for the plot

    Returns
    -------
    str
        Caption for the figure
    """
    return neat_plot(out_dir, all_datasets, image_filename, title, dark=True)


def spark_line(out_dir: Path, all_datasets: List[Union[TimeSeriesAnnual, TimeSeriesMonthly, TimeSeriesIrregular]],
               image_filename: str, title: str, dark: bool = False, yrange: List[float] = None,
               color_override=None) -> str:
    NON_STANDARD_PARAMETER_SET = copy.deepcopy(STANDARD_PARAMETER_SET)
    NON_STANDARD_PARAMETER_SET['axes.grid'] = False

    sns.set(font='Franklin Gothic Book', rc=NON_STANDARD_PARAMETER_SET)
    fig, axs = plt.subplots(1)
    fig.set_size_inches(16 / 9, 9 / 9)
    fig.tight_layout()
    fig.subplots_adjust(left=0.0, bottom=0.0, right=1, top=1)
    zords = add_data_sets(plt.gca(), all_datasets, wmo=True, uncertainty=False)
    axs.spines['top'].set_visible(False)
    axs.spines['right'].set_visible(False)
    axs.spines['bottom'].set_visible(False)
    axs.spines['left'].set_visible(False)

    if color_override is not None:
        for line in plt.gca().get_lines():
            line.set_color(color_override)

    plt.savefig(out_dir / image_filename)
    plt.savefig(out_dir / image_filename.replace('png', 'pdf'))
    plt.savefig(out_dir / image_filename.replace('png', 'svg'))
    plt.close('all')

    sns.set(font='Franklin Gothic Heavy', rc=STANDARD_PARAMETER_SET)

    return ''


def simplified_line(out_dir: Path, all_datasets: List[Union[TimeSeriesAnnual, TimeSeriesMonthly, TimeSeriesIrregular]],
                    image_filename: str, title: str, dark: bool = False, yrange: List[float] = None,
                    color_override=None) -> str:
    main_colour = '#fcb679'
    if color_override is not None:
        main_colour = color_override

    ORANGE_PARAMETER_SET = {
        'axes.axisbelow': False,
        'axes.labelsize': 35,
        'xtick.labelsize': 35,
        'ytick.labelsize': 35,
        'axes.edgecolor': main_colour,
        'axes.facecolor': 'None',

        'axes.grid.axis': 'y',
        'grid.color': '#fcb679',
        'grid.alpha': 0.5,

        'axes.labelcolor': main_colour,
        'axes.linewidth': 4,
        'axes.labelpad': 24,

        'axes.spines.left': True,
        'axes.spines.right': False,
        'axes.spines.top': False,

        'figure.facecolor': 'white',
        'lines.solid_capstyle': 'round',
        'patch.edgecolor': 'w',
        'patch.force_edgecolor': True,
        'text.color': main_colour,

        'xtick.bottom': True,
        'xtick.color': main_colour,
        'xtick.direction': 'out',
        'xtick.top': False,
        'xtick.labelbottom': True,
        'xtick.major.width': 4,
        'xtick.major.pad': 11,

        'ytick.major.width': 4,
        'ytick.color': main_colour,
        'ytick.direction': 'out',
        'ytick.left': True,
        'ytick.right': False,
        'ytick.major.pad': 11,
    }

    ORANGE_PARAMETER_SET['axes.grid'] = False

    start_years = []
    end_years = []
    for ds in all_datasets:
        s, e = ds.get_first_and_last_year()
        start_years.append(s)
        end_years.append(e)

    start_year = np.min(start_years)
    end_year = np.max(end_years)

    sns.set(font='Franklin Gothic Heavy', rc=ORANGE_PARAMETER_SET)
    fig, axs = plt.subplots(1)
    fig.set_size_inches(16, 9)
    fig.tight_layout()
    zords = add_data_sets(plt.gca(), all_datasets, wmo=True, uncertainty=False)
    axs.spines['top'].set_visible(False)
    axs.spines['right'].set_visible(False)

    axs.spines['bottom'].set_bounds(start_year, end_year)

    if color_override is not None:
        for line in plt.gca().get_lines():
            line.set_color(color_override)

    plt.xticks([start_year, end_year])

    if all_datasets[0].metadata["variable"] == 'tas':
        axs.spines['left'].set_bounds(0, 1.5)
        plt.yticks([0, 1.5])
    elif all_datasets[0].metadata["variable"] == 'co2':
        axs.spines['left'].set_bounds(340, 420)
        plt.yticks([340, 420])
    elif all_datasets[0].metadata["variable"] == 'ohc2k':
        axs.spines['left'].set_bounds(-350, 150)
        plt.yticks([-350, 150])
    elif all_datasets[0].metadata["variable"] == 'sealevel':
        axs.spines['left'].set_bounds(0, 115)
        plt.yticks([0, 115])
    elif all_datasets[0].metadata["variable"] == 'mhw':
        axs.spines['left'].set_bounds(45, 100)
        plt.yticks([45, 100])
    elif all_datasets[0].metadata["variable"] == 'arctic_ice':
        axs.spines['left'].set_bounds(-2, 2.5)
        plt.yticks([-2, 2.5])
    elif all_datasets[0].metadata["variable"] == 'glacier':
        axs.spines['left'].set_bounds(-27, 5)
        plt.yticks([-27, 5])
    elif all_datasets[0].metadata["variable"] == 'greenland':
        axs.spines['left'].set_bounds(-5000, 2000)
        plt.yticks([-5000, 2000])
    elif all_datasets[0].metadata["variable"] == 'antarctica':
        axs.spines['left'].set_bounds(-3000, 1000)
        plt.yticks([-3000, 1000])
    elif all_datasets[0].metadata["variable"] == 'nino34':
        axs.spines['left'].set_bounds(-3, 3)
        plt.yticks([-3, 3])

    plt.savefig(out_dir / image_filename)
    plt.savefig(out_dir / image_filename.replace('png', 'pdf'))
    plt.savefig(out_dir / image_filename.replace('png', 'svg'), bbox_inches='tight', transparent=True)
    plt.close('all')

    sns.set(font='Franklin Gothic Heavy', rc=STANDARD_PARAMETER_SET)

    caption = 'Source: '
    display_names = []
    total_length = 8
    for ds in all_datasets:
        if total_length > 40:
            display_names.append('<br>' + ds.metadata['display_name'])
            total_length = len(ds.metadata['display_name'])
        else:
            display_names.append(ds.metadata['display_name'])
            total_length += len(ds.metadata['display_name']) + 2

    #    display_names = [x.metadata['display_name'] for x in all_datasets]
    caption += ', '.join(display_names)

    return caption


def neat_plot(out_dir: Path, all_datasets: List[Union[TimeSeriesAnnual, TimeSeriesMonthly, TimeSeriesIrregular]],
              image_filename: str, title: str, dark: bool = False, yrange: List[float] = None) -> str:
    """
    Create the standard annual plot

    Parameters
    ----------
    out_dir: Path
        Directory to which the figure will be written
    all_datasets: List[Union[TimeSeriesAnnual, TimeSeriesMonthly, TimeSeriesIrregular]]
        list of datasets to be plotted
    image_filename: str
        filename for the figure. Must end in .png
    title: str
        title for the plot
    dark: bool
        set to True to plot using a dark background

    Returns
    -------
    str
        Caption for the figure is returned
    """
    sns.set(font='Franklin Gothic Book', rc=STANDARD_PARAMETER_SET)
    if dark:
        sns.set(font='Franklin Gothic Book', rc=DARK_PARAMETER_SET)

    caption = caption_builder(all_datasets)

    plt.figure(figsize=[16, 9])
    zords = add_data_sets(plt.gca(), all_datasets, dark=dark)
    ds = all_datasets[-1]

    sns.despine(right=True, top=True, left=True)

    add_labels(plt.gca(), ds)

    if yrange is not None:
        plt.gca().set_ylim(yrange[0], yrange[1])

    _, _, yticks = set_yaxis(plt.gca(), ds)
    _, _, xticks = set_xaxis(plt.gca())
    plt.yticks(yticks)
    plt.xticks(xticks)

    after_plot(zords, all_datasets, title)

    plt.savefig(out_dir / image_filename, bbox_inches=Bbox([[0.8, 0], [14.5, 9]]))
    plt.savefig(out_dir / image_filename.replace('png', 'pdf'))
    plt.savefig(out_dir / image_filename.replace('png', 'svg'))
    plt.close('all')

    return caption


def animated_plot(out_dir: Path, all_datasets: List[Union[TimeSeriesAnnual, TimeSeriesMonthly, TimeSeriesIrregular]],
                  image_filename: str, title: str, dark: bool = False, yrange: List[float] = None) -> str:
    """
    Create the standard annual plot

    Parameters
    ----------
    out_dir: Path
        Directory to which the figure will be written
    all_datasets: List[Union[TimeSeriesAnnual, TimeSeriesMonthly, TimeSeriesIrregular]]
        list of datasets to be plotted
    image_filename: str
        filename for the figure. Must end in .png
    title: str
        title for the plot
    dark: bool
        set to True to plot using a dark background

    Returns
    -------
    str
        Caption for the figure is returned
    """
    sns.set(font='Franklin Gothic Book', rc=STANDARD_PARAMETER_SET)
    if dark:
        sns.set(font='Franklin Gothic Book', rc=DARK_PARAMETER_SET)

    caption = caption_builder(all_datasets)

    start_year, end_year = get_start_and_end_year(all_datasets)

    for plot_to_year in range(start_year + 1, end_year + 1):

        plt.figure(figsize=[16, 9])
        zords = add_data_sets(plt.gca(), all_datasets, dark=dark, uncertainty=False,
                              subrange=[start_year, plot_to_year])
        ds = all_datasets[-1]

        sns.despine(right=True, top=True, left=True)

        add_labels(plt.gca(), ds)

        if yrange is not None:
            plt.gca().set_ylim(yrange[0], yrange[1])

        _, _, yticks = set_yaxis(plt.gca(), ds)
        _, _, xticks = set_xaxis(plt.gca())
        plt.yticks(yticks)
        plt.xticks(xticks)

        after_plot(zords, all_datasets, title)

        plt.savefig(out_dir / f'{image_filename}_{plot_to_year - start_year:03d}',
                    bbox_inches=Bbox([[0.8, 0], [14.5, 9]]), transparent=True, dpi=300)

        plt.close('all')

    return caption


def wmo_plot(out_dir: Path, all_datasets: List[Union[TimeSeriesAnnual, TimeSeriesMonthly, TimeSeriesIrregular]],
             image_filename: str, title: str, dark: bool = False, dot_year=None, yrange: List[float] = None) -> str:
    """
    Create the standard annual plot

    Parameters
    ----------
    out_dir: Path
        Directory to which the figure will be written
    all_datasets: List[Union[TimeSeriesAnnual, TimeSeriesMonthly, TimeSeriesIrregular]]
        list of datasets to be plotted
    image_filename: str
        filename for the figure. Must end in .png
    title: str
        title for the plot
    dark: bool
        set to True to plot using a dark background

    Returns
    -------
    str
        Caption for the figure is returned
    """
    sns.set(font='Franklin Gothic Book', rc=STANDARD_PARAMETER_SET)

    caption = caption_builder(all_datasets)

    plt.figure(figsize=[16, 9])

    if all_datasets[0].metadata['variable'] == 'tas':
        zords = add_data_sets(plt.gca(), all_datasets, wmo=True, uncertainty=False, dot_year=dot_year)
    else:
        zords = add_data_sets(plt.gca(), all_datasets, wmo=True, dot_year=dot_year)

    if all_datasets[0].metadata['variable'] == 'co2':
        plt.plot([1984, 2025], [278.3, 278.3], linestyle='--', color='darkgrey')
        plt.text(2025, 276, "Pre-industrial baseline", fontsize=23,
                 horizontalalignment='right', verticalalignment='top')
        plt.gca().set_ylim([259,440])

    ds = all_datasets[-1]

    sns.despine(right=True, top=True, left=True, bottom=True)

    ylabel = add_labels(plt.gca(), ds)

    if yrange is not None:
        plt.gca().set_ylim(yrange[0], yrange[1])

    _, _, yticks = set_yaxis(plt.gca(), ds)
    _, _, xticks = set_xaxis(plt.gca())

    # show the first and last year in the datasets
    first_year, last_year = get_start_and_end_year(all_datasets)
    if abs(first_year - xticks[0]) > 0.071 * (plt.gca().get_xlim()[1] - plt.gca().get_xlim()[0]):
        xticks = np.insert(xticks, 0, first_year)
    else:
        xticks[0] = first_year
    if abs(last_year - xticks[-1]) > 0.071 * (plt.gca().get_xlim()[1] - plt.gca().get_xlim()[0]):
        xticks = np.insert(xticks, -1, last_year)
    else:
        xticks[-1] = last_year

    plt.yticks(yticks)
    plt.xticks(xticks)

    # Add the units to the top of the yaxis and remove it from the yaxis
    plt.gca().set_ylabel("")
    plt.text(
        plt.gca().get_xlim()[0],
        yticks[-1],
        ylabel,
        horizontalalignment='left',
        fontsize=23,
        verticalalignment='center'
    )

    after_plot(zords, all_datasets, title, legend=True, created=False)

    plt.savefig(out_dir / image_filename, bbox_inches=Bbox([[0.8, 0], [14.5, 9]]))
    plt.savefig(out_dir / image_filename.replace('png', 'pdf'))
    plt.savefig(out_dir / image_filename.replace('png', 'svg'))
    plt.close('all')
    return caption


def records_plot(out_dir: Path, all_datasets: List[TimeSeriesAnnual], image_filename: str, title: str,
                 dark: bool = False) -> str:
    sns.set(font='Franklin Gothic Book', rc=STANDARD_PARAMETER_SET)

    caption = caption_builder(all_datasets)

    plt.figure(figsize=[16, 9])

    record_margins = []
    for ds in all_datasets:
        rds = ds.record_margins()
        rds.df.data = rds.df.data - 0.0
        record_margins.append(rds)

    zords = add_data_sets(plt.gca(), record_margins, dark=dark, marker=True)

    ds = all_datasets[-1]

    sns.despine(right=True, top=True, left=True)

    add_labels(plt.gca(), ds)

    _, _, yticks = set_yaxis(plt.gca(), ds)
    _, _, xticks = set_xaxis(plt.gca())
    plt.yticks(yticks)
    plt.xticks(xticks)

    after_plot(zords, all_datasets, title)

    plt.savefig(out_dir / image_filename, bbox_inches=Bbox([[0.8, 0], [14.5, 9]]))
    plt.savefig(out_dir / image_filename.replace('png', 'pdf'))
    plt.savefig(out_dir / image_filename.replace('png', 'svg'))
    plt.close('all')
    return caption


def decade_plot(out_dir: Path, all_datasets: List[TimeSeriesAnnual], image_filename: str, title: str) -> str:
    """
    Decadal plot

    Parameters
    ----------
    out_dir: Path
        Path of the directory to which the image will be written
    all_datasets: List[TimeSeriesAnnual]
        List of datasets of type :class:`.TimeSeriesAnnual` to be plotted.
    image_filename: str
        Name for the image file, should end in .png
    title: str
        Title for the image, will appear at the top of the figure

    Returns
    -------
    str
        Caption for the figure
    """
    caption = ""

    sns.set(font='Franklin Gothic Book', rc=STANDARD_PARAMETER_SET)

    zords = []
    plt.figure(figsize=[16, 9])
    for i, ds in enumerate(all_datasets):
        col = ds.metadata['colour']
        zord = ds.metadata['zpos']
        zords.append(zord)
        plt.plot(ds.df['year'], ds.df['data'], label=ds.metadata['display_name'], color=col, zorder=zord,
                 alpha=0.0)

        for j in range(len(ds.df['year'])):
            plt.plot([ds.df['year'][j] - 9, ds.df['year'][j]],
                     [ds.df['data'][j], ds.df['data'][j]], color=col, zorder=zord)

    ds = all_datasets[-1]
    sns.despine(right=True, top=True, left=True)

    add_labels(plt.gca(), ds)

    _, _, yticks = set_yaxis(plt.gca(), ds)
    _, _, xticks = set_xaxis(plt.gca())
    plt.yticks(yticks)
    plt.xticks(xticks)

    plt.tick_params(
        axis='y',  # changes apply to the x-axis
        which='both',  # both major and minor ticks are affected
        left=False,  # ticks along the bottom edge are off
        right=False,  # ticks along the top edge are off
        labelright=False)

    plt.legend()
    # get handles and labels
    handles, labels = plt.gca().get_legend_handles_labels()
    # specify order of items in legend
    order = np.flip(np.argsort(zords))
    # add legend to plot
    leg = plt.legend([handles[idx] for idx in order], [labels[idx] for idx in order],
                     frameon=False, prop={'size': 20}, labelcolor='linecolor',
                     handlelength=0, handletextpad=0.3, loc="upper left", bbox_to_anchor=(0.02, 0.96))
    for line in leg.get_lines():
        line.set_linewidth(3.0)
    for item in leg.legend_handles:
        item.set_visible(False)

    ylim = plt.gca().get_ylim()
    yloc = ylim[1] + 0.005 * (ylim[1] - ylim[0])

    if ds.metadata['actual']:
        subtitle = ''
    else:
        subtitle = f"Compared to {ds.metadata['climatology_start']}-" \
                   f"{ds.metadata['climatology_end']} average"

    plt.text(plt.gca().get_xlim()[0], yloc, subtitle, fontdict={'fontsize': 30})
    plt.gca().set_title(title, pad=35, fontdict={'fontsize': 40}, loc='left')

    plt.savefig(out_dir / image_filename)
    plt.savefig(out_dir / image_filename.replace('png', 'pdf'))
    plt.savefig(out_dir / image_filename.replace('png', 'svg'))
    plt.close('all')
    return caption


def monthly_plot(out_dir: Path, all_datasets: List[TimeSeriesMonthly], image_filename: str, title: str) -> str:
    """
    Create the standard monthly plot

    Parameters
    ----------
    out_dir: Path
        Path of directory to which the image will be written
    all_datasets: List[TimeSeriesMonthly]
        List of datasets of type :class:`.TimeSeriesMonthly` to plot
    image_filename: str
        File name for the image
    title: str
        Title which will appear at the top of the figure.

    Returns
    -------
    str
        Caption for the figure
    """
    sns.set(font='Franklin Gothic Book', rc=STANDARD_PARAMETER_SET)

    caption = caption_builder(all_datasets)

    plt.figure(figsize=[16, 9])
    zords = add_data_sets(plt.gca(), all_datasets)

    ds = all_datasets[-1]

    sns.despine(right=True, top=True, left=True)

    add_labels(plt.gca(), ds)

    _, _, yticks = set_yaxis(plt.gca(), ds)
    _, _, xticks = set_xaxis(plt.gca())
    plt.yticks(yticks)
    plt.xticks(xticks)

    after_plot(zords, all_datasets, title)

    plt.savefig(out_dir / image_filename, bbox_inches=Bbox([[0.8, 0], [14.5, 9]]))
    plt.savefig(out_dir / image_filename.replace('png', 'pdf'))
    plt.savefig(out_dir / image_filename.replace('png', 'svg'))
    plt.close('all')
    return caption


def wmo_monthly_plot(out_dir: Path, all_datasets: List[TimeSeriesMonthly], image_filename: str, title: str) -> str:
    """
    Create the standard monthly plot

    Parameters
    ----------
    out_dir: Path
        Path of directory to which the image will be written
    all_datasets: List[TimeSeriesMonthly]
        List of datasets of type :class:`.TimeSeriesMonthly` to plot
    image_filename: str
        File name for the image
    title: str
        Title which will appear at the top of the figure.

    Returns
    -------
    str
        Caption for the figure
    """
    sns.set(font='Franklin Gothic Book', rc=STANDARD_PARAMETER_SET)

    caption = caption_builder(all_datasets)

    plt.figure(figsize=[16, 9])
    zords = add_data_sets(plt.gca(), all_datasets, wmo=True)

    ds = all_datasets[-1]

    sns.despine(right=True, top=True, left=True)

    add_labels(plt.gca(), ds)

    _, _, yticks = set_yaxis(plt.gca(), ds)
    _, _, xticks = set_xaxis(plt.gca())
    plt.yticks(yticks)
    plt.xticks(xticks)

    after_plot(zords, all_datasets, title, created=False)

    plt.savefig(out_dir / image_filename, bbox_inches=Bbox([[0.8, 0], [14.5, 9]]))
    plt.savefig(out_dir / image_filename.replace('png', 'pdf'))
    plt.savefig(out_dir / image_filename.replace('png', 'svg'))
    plt.close('all')
    return caption


def marine_heatwave_plot(out_dir: Path, all_datasets: List[TimeSeriesAnnual], image_filename: str, _) -> str:
    """
    Marine heatwave and coldspell plot, which shows the ocean area affected by marine heatwaves and coldspells
    annually since the early 1980s

    Parameters
    ----------
    out_dir: Path
        Path of the directory to which the image will be written
    all_datasets: List[TimeSeriesAnnual]
        List of data sets of type :class:`.TimeSeriesAnnual` to plot
    image_filename: str
        File name for the image, should end in .png

    Returns
    -------
    str
        Caption for the figure
    """
    sns.set(font='Franklin Gothic Book', rc=STANDARD_PARAMETER_SET)

    mcs = []
    mhw = []
    for ds in all_datasets:
        if ds.metadata['variable'] == 'mcs':
            mcs.append(ds)
        if ds.metadata['variable'] == 'mhw':
            mhw.append(ds)

    zords = []
    plt.figure(figsize=[16, 9])
    for i, ds in enumerate(mcs):
        col = ds.metadata['colour']
        zord = ds.metadata['zpos']
        zords.append(zord)
        start_year, end_year = ds.get_first_and_last_year()
        date_range = f"{start_year}-{end_year}"
        plt.plot(ds.df['year'], ds.df['data'], label=f'Marine cold spells ({date_range})', color=col, zorder=zord,
                 linewidth=3)
    for i, ds in enumerate(mhw):
        col = ds.metadata['colour']
        zord = ds.metadata['zpos']
        zords.append(zord)
        plt.plot(ds.df['year'], ds.df['data'], label=f'Marine heatwaves ({date_range})', color=col, zorder=zord,
                 linewidth=3)

    sns.despine(right=True, top=True, left=True)

    plot_units = '%'
    plt.xlabel('Year')
    plt.ylabel(plot_units, rotation=0, labelpad=10)

    plt.gca().set_ylim(0, 65)
    yticks = np.arange(0, 101, 10)

    xlims = plt.gca().get_xlim()
    _, _, xticks = set_lo_hi_ticks(xlims, 5.)

    plt.yticks(yticks)
    plt.xticks(xticks)

    plt.tick_params(
        axis='y',  # changes apply to the x-axis
        which='both',  # both major and minor ticks are affected
        left=False,  # ticks along the bottom edge are off
        right=False,  # ticks along the top edge are off
        labelright=False)

    plt.legend()
    # get handles and labels
    handles, labels = plt.gca().get_legend_handles_labels()
    # specify order of items in legend
    order = np.flip(np.argsort(zords))
    # add legend to plot
    loc = "lower left"
    bbox_to_anchor = (0.02, 0.02)

    leg = plt.legend([handles[idx] for idx in order], [labels[idx] for idx in order],
                     frameon=False, prop={'size': 30}, labelcolor='linecolor',
                     handlelength=0, handletextpad=0.3, loc=loc, bbox_to_anchor=bbox_to_anchor)
    for line in leg.get_lines():
        line.set_linewidth(3.0)
    for item in leg.legend_handles:
        item.set_visible(False)

    ylim = plt.gca().get_ylim()
    yloc = ylim[1] + 0.005 * (ylim[1] - ylim[0])

    title = 'Area affected by marine heatwaves and cold spells'
    subtitle = '% of ocean area affected, 1982-2021'

    plt.text(plt.gca().get_xlim()[0], yloc, subtitle, fontdict={'fontsize': 30})
    plt.gca().set_title(title, pad=35, fontdict={'fontsize': 40}, loc='left')

    plt.savefig(out_dir / image_filename, bbox_inches=Bbox([[0.8, 0], [14.5, 9]]))
    plt.savefig(out_dir / image_filename.replace('png', 'pdf'))
    plt.savefig(out_dir / image_filename.replace('png', 'svg'))
    plt.close('all')
    return "Figure showing the percentage of ocean area affected by " \
           "marine heatwaves and marine cold spells each year since 1982"


def arctic_sea_ice_plot(out_dir: Path, all_datasets: List[TimeSeriesMonthly], image_filename: str, _) -> str:
    """
    Generate figure showing the March and September sea ice extent anomalies for the input datasets.

    Parameters
    ----------
    out_dir: Path
        Directory to which the image will be written
    all_datasets: List[TimeSeriesMonthly]
        List of data sets of type :class:`.TimeSeriesMonthly` to be plotted
    image_filename: str
        File name for the image, should end in .png.

    Returns
    -------
    str
        Caption for the figure
    """
    sns.set(font='Franklin Gothic Book', rc=STANDARD_PARAMETER_SET)

    # march_colors = ['#56b4e9', '#009e73', '#5473ff']
    # september_colors = ['#e69f00', '#d55e00', '#ff6b54']
    march_colors = ['#204e96', '#23abd1', '#008F90', '#598bd9', '#6d84d1']
    september_colors = ['#f5a729', '#EE4391', '#F36F21', '#edc380', '#d1776d']

    plt.figure(figsize=[16, 9])
    for i, ds in enumerate(all_datasets):
        subds = ds.make_annual_by_selecting_month(3)
        start_year, end_year = subds.get_first_and_last_year()
        date_range = f"{start_year}-{end_year}"
        plt.plot(subds.df['year'], subds.df['data'], label=f"{ds.metadata['name']} March ({date_range})",
                 color=march_colors[i], linewidth=3)

    for i, ds in enumerate(all_datasets):
        subds = ds.make_annual_by_selecting_month(9)
        start_year, end_year = subds.get_first_and_last_year()
        date_range = f"{start_year}-{end_year}"
        plt.plot(subds.df['year'], subds.df['data'], label=f"{ds.metadata['name']} September ({date_range})",
                 color=september_colors[i], linewidth=3)

    ds = all_datasets[-1]

    sns.despine(right=True, top=True, left=True)

    plot_units = add_labels(plt.gca(), ds)

    _, _, yticks = set_yaxis(plt.gca(), ds)
    xlims = plt.gca().get_xlim()
    _, _, xticks = set_lo_hi_ticks(xlims, 5.)
    plt.yticks(yticks)
    plt.xticks(xticks)

    plt.tick_params(
        axis='y',  # changes apply to the x-axis
        which='both',  # both major and minor ticks are affected
        left=False,  # ticks along the bottom edge are off
        right=False,  # ticks along the top edge are off
        labelright=False)

    plt.legend()
    # get handles and labels
    handles, labels = plt.gca().get_legend_handles_labels()
    # add legend to plot
    loc = "upper right"
    bbox_to_anchor = (0.96, 0.96)
    leg = plt.legend(handles, labels,
                     frameon=False, prop={'size': 20}, labelcolor='linecolor',
                     handlelength=0, handletextpad=0.3, loc=loc, bbox_to_anchor=bbox_to_anchor)
    for line in leg.get_lines():
        line.set_linewidth(3.0)
    for item in leg.legend_handles:
        item.set_visible(False)

    ylim = plt.gca().get_ylim()
    yloc = ylim[1] + 0.005 * (ylim[1] - ylim[0])

    title = f'Arctic sea-ice extent in March and September'
    subtitle = f"Difference from {ds.metadata['climatology_start']}-" \
               f"{ds.metadata['climatology_end']} average"

    plt.text(plt.gca().get_xlim()[0], yloc, subtitle, fontdict={'fontsize': 30})
    plt.gca().set_title(title, pad=35, fontdict={'fontsize': 40}, loc='left')

    plt.savefig(out_dir / image_filename, bbox_inches=Bbox([[0.8, 0], [14.5, 9]]))
    plt.savefig(out_dir / image_filename.replace('png', 'pdf'))
    plt.savefig(out_dir / image_filename.replace('png', 'svg'))
    plt.close('all')

    caption = f"Arctic sea ice extent (shown as differences from the " \
              f"{ds.metadata['climatology_start']}-{ds.metadata['climatology_end']} average) " \
              f"from 1979 to {end_year}. Two months are shown - March and September - " \
              f"at the annual maximum and minimum extents respectively."

    return caption


def antarctic_sea_ice_plot(out_dir: Path, all_datasets: List[TimeSeriesMonthly], image_filename: str, _) -> str:
    """
    Generate figure showing the February and September Antarctic sea ice extent anomalies for the input datasets.

    Parameters
    ----------
    out_dir: Path
        Directory to which the image will be written
    all_datasets: List[TimeSeriesMonthly]
        List of data sets of type :class:`.TimeSeriesMonthly` to be plotted
    image_filename: str
        File name for the image, should end in .png.

    Returns
    -------
    str
        Caption for the figure
    """
    sns.set(font='Franklin Gothic Book', rc=STANDARD_PARAMETER_SET)
    february_colors = ['#f5a729', '#ED1C24', '#F36F21', '#edc380', '#d1776d']
    september_colors = ['#204e96', '#23abd1', '#008F90', '#598bd9', '#6d84d1']

    plt.figure(figsize=[16, 9])
    for i, ds in enumerate(all_datasets):
        subds = ds.make_annual_by_selecting_month(2)
        start_year, end_year = subds.get_first_and_last_year()
        date_range = f"{start_year}-{end_year}"
        plt.plot(subds.df['year'], subds.df['data'], label=f"{ds.metadata['name']} February ({date_range})",
                 color=february_colors[i], linewidth=3)

    for i, ds in enumerate(all_datasets):
        subds = ds.make_annual_by_selecting_month(9)
        start_year, end_year = subds.get_first_and_last_year()
        date_range = f"{start_year}-{end_year}"
        plt.plot(subds.df['year'], subds.df['data'], label=f"{ds.metadata['name']} September ({date_range})",
                 color=september_colors[i], linewidth=3)

    ds = all_datasets[-1]

    sns.despine(right=True, top=True, left=True)

    plot_units = ds.metadata['units']
    if plot_units in FANCY_UNITS:
        plot_units = FANCY_UNITS[plot_units]
    plt.xlabel('Year')
    plt.ylabel(plot_units, rotation=90, labelpad=10)

    ylims = plt.gca().get_ylim()
    _, _, yticks = set_lo_hi_ticks(ylims, 0.2)
    if len(yticks) > 10:
        _, _, yticks = set_lo_hi_ticks(ylims, 0.5)

    xlims = plt.gca().get_xlim()
    _, _, xticks = set_lo_hi_ticks(xlims, 5.)

    plt.yticks(yticks)
    plt.xticks(xticks)

    plt.tick_params(
        axis='y',  # changes apply to the x-axis
        which='both',  # both major and minor ticks are affected
        left=False,  # ticks along the bottom edge are off
        right=False,  # ticks along the top edge are off
        labelright=False)

    plt.legend()
    # get handles and labels
    handles, labels = plt.gca().get_legend_handles_labels()
    # add legend to plot
    loc = "upper left"
    bbox_to_anchor = (0.05, 0.96)
    leg = plt.legend(handles, labels,
                     frameon=False, prop={'size': 20}, labelcolor='linecolor',
                     handlelength=0, handletextpad=0.3, loc=loc, bbox_to_anchor=bbox_to_anchor)
    for line in leg.get_lines():
        line.set_linewidth(3.0)
    for item in leg.legend_handles:
        item.set_visible(False)

    ylim = plt.gca().get_ylim()
    yloc = ylim[1] + 0.005 * (ylim[1] - ylim[0])

    title = f'Antarctic sea-ice extent ({plot_units})'
    subtitle = f"Difference from {ds.metadata['climatology_start']}-" \
               f"{ds.metadata['climatology_end']} average"

    plt.text(plt.gca().get_xlim()[0], yloc, subtitle, fontdict={'fontsize': 30})
    plt.gca().set_title(title, pad=35, fontdict={'fontsize': 40}, loc='left')

    plt.savefig(out_dir / image_filename, bbox_inches=Bbox([[0.8, 0], [14.5, 9]]))
    plt.savefig(out_dir / image_filename.replace('png', 'pdf'))
    plt.savefig(out_dir / image_filename.replace('png', 'svg'))
    plt.close('all')

    caption = f"Antarctic sea ice extent (shown as differences from the " \
              f"{ds.metadata['climatology_start']}-{ds.metadata['climatology_end']} average) " \
              f"from 1979 to {end_year}. Two months are shown - September and February - " \
              f"at the annual maximum and minimum extents respectively."

    return caption


def cherry_plot(out_dir: Path, all_datasets: List[Union[TimeSeriesAnnual, TimeSeriesMonthly, TimeSeriesIrregular]],
                image_filename: str, title: str) -> str:
    cherry_params = {
        'axes.axisbelow': False,
        'axes.labelsize': 20,
        'xtick.labelsize': 15,
        'ytick.labelsize': 0,
        'axes.edgecolor': '#d13d64',
        'axes.facecolor': 'None',

        'axes.grid.axis': 'x',
        'grid.color': '#d13d64',
        'grid.alpha': 0.2,

        'axes.labelcolor': '#d13d64',

        'axes.spines.left': False,
        'axes.spines.right': False,
        'axes.spines.top': False,
        'axes.spines.bottom': False,

        'figure.facecolor': 'white',
        'lines.solid_capstyle': 'round',
        'patch.edgecolor': 'w',
        'patch.force_edgecolor': True,
        'text.color': 'dimgrey',

        'xtick.bottom': True,
        'xtick.color': '#d13d64',
        'xtick.direction': 'out',
        'xtick.top': False,
        'xtick.labelbottom': True,

        'ytick.major.width': 0.4,
        'ytick.color': '#d13d64',
        'ytick.direction': 'out',
        'ytick.left': False,
        'ytick.right': False
    }

    sns.set(font='Franklin Gothic Book', rc=cherry_params)

    ds = all_datasets[0]

    plt.figure(figsize=[16, 8])
    date_range = ds.get_string_date_range()
    col = ds.metadata['colour']

    plt.scatter(ds.df['year'], ds.df['data'], s=100, alpha=0.4,
                label=f"{ds.metadata['display_name']} ({date_range})",
                color=col, zorder=10, linewidth=1)

    sns.despine(right=True, top=True, left=True, bottom=True)

    march15 = date(2003, 3, 15).timetuple().tm_yday
    april1 = date(2003, 4, 1).timetuple().tm_yday
    april15 = date(2003, 4, 15).timetuple().tm_yday
    may1 = date(2003, 5, 1).timetuple().tm_yday

    xlims = plt.gca().get_xlim()
    xlims = [xlims[0] - 45, xlims[1]]

    plt.plot(xlims, [march15, march15], color='#d13d64', zorder=1)
    plt.plot(xlims, [april1, april1], color='#d13d64', zorder=1)
    plt.plot(xlims, [april15, april15], color='#d13d64', zorder=1)
    plt.plot(xlims, [may1, may1], color='#d13d64', zorder=1)

    plt.text(xlims[0], march15 + 1, 'March 15', color='#d13d64')
    plt.text(xlims[0], april1 + 1, 'April 1', color='#d13d64')
    plt.text(xlims[0], april15 + 1, 'April 15', color='#d13d64')
    plt.text(xlims[0], may1 + 1, 'May 1', color='#d13d64')

    plt.gca().set_title(title, pad=35, fontdict={'fontsize': 40},
                        color='#d13d64', x=0.37, y=0.95)

    plt.savefig(out_dir / image_filename, bbox_inches=Bbox([[0.8, 0], [14.5, 9]]))
    plt.savefig(out_dir / image_filename.replace('png', 'pdf'))
    plt.savefig(out_dir / image_filename.replace('png', 'svg'))
    plt.close('all')

    return ''


def trends_plot(out_dir: Path, in_all_datasets: List[TimeSeriesAnnual],
                image_filename: str, title: str, order: list = [], print_trends: bool = False) -> str:
    """
    Trend figure which shows the mean and range of the trends from the input data sets over four 30-year periods:
    1901-1930, 1931-1960, 1961-1990 and 1991-present. This is set up to work with WMO RA and Africa Subregion
    timeseries.

    Parameters
    ----------
    out_dir: Path
        Path of the directory to which the figure will be written
    in_all_datasets: List[TimeSeriesAnnual]
        List of data sets of type :class:`.TimeSeriesAnnual` to be plotted
    image_filename: str
        File name for the output figure
    title: str
        Title of the figure, appears at the top of the figure
    order: list
        The order in which the variables will be plotted, from left to right, in each sub-block

    Returns
    -------
    str
        Caption for the figure
    """
    final_year = 2025
    # print_trends = True

    caption = f'Figure shows the trends for four sub-periods (1901-1930, 1931-1960, 1961-1990 and 1991-{final_year}. ' \
              f'Coloured bars show the mean trend for each region and the black vertical lines indicate the range ' \
              f'of different estimates.'

    # get list of all unique variables
    variables = get_list_of_unique_variables(in_all_datasets)
    names = []
    for variable in variables:
        names.append(equivalence(variable))
    superset = superset_dataset_list(in_all_datasets, variables)
    series_count = len(superset)

    colours = ['#f33d3d', '#ffd465', '#9dd742',
               '#84d1cd', '#848dd1', '#cf84d1', '#b4b4b4']
    sns.set(font='Franklin Gothic Book', rc={
        'axes.axisbelow': False,
        'axes.labelsize': 25,
        'xtick.labelsize': 15,
        'ytick.labelsize': 25,
        'axes.edgecolor': 'lightgrey',
        'axes.facecolor': 'None',

        'grid.alpha': 0.0,

        'axes.labelcolor': 'dimgrey',

        'axes.spines.left': True,
        'axes.spines.right': False,
        'axes.spines.top': False,
        'axes.spines.bottom': False,

        'figure.facecolor': 'white',
        'lines.solid_capstyle': 'round',
        'patch.edgecolor': 'w',
        'patch.force_edgecolor': True,
        'text.color': 'dimgrey',

        'xtick.bottom': False,
        'xtick.top': False,
        'xtick.labelbottom': False,

        'ytick.major.width': 0.4,
        'ytick.color': 'dimgrey',
        'ytick.direction': 'out',
        'ytick.left': False,
        'ytick.right': False})

    plt.figure(figsize=[16, 9])

    plt.plot([1901, 2022], [0., 0.], color='lightgrey')

    # switch variable that alternates the drawing of a grey background on the trend plots
    grey_background = True

    for start_end in [[1901, 1930],
                      [1931, 1960],
                      [1961, 1990],
                      [1991, final_year]]:

        y1 = start_end[0]
        y2 = start_end[1]

        if grey_background:
            grey_background = False
            rect = patches.Rectangle((y1, -0.2), y2 - y1 + 1, 1.2, color='#eeeeee')
            plt.gca().add_patch(rect)
        else:
            grey_background = True

        # calculate trend for each data set
        for i in range(series_count):
            pos_ind = variables.index(order[i])
            all_datasets = superset[pos_ind]

            mean_trend, min_trend, max_trend = calculate_trends(all_datasets, y1, y2)
            try:
                min_rank, max_rank = calculate_ranks(all_datasets, final_year)
            except ValueError:
                min_rank = None
                max_rank = None
            mean_value, min_value, max_value = calculate_values(all_datasets, final_year)

            if print_trends:
                print(f'{names[pos_ind]}  {final_year} {mean_value:.2f} ({min_value:.2f}-{max_value:.2f}), '
                      f'rank: {min_rank}-{max_rank}')
                print(f'{start_end[0]}-{start_end[1]} {mean_trend:.2f} ({min_trend:.2f}-{max_trend:.2f})')

            interset_delta = 0.4
            width = (30. - 2 * interset_delta) / float(series_count)
            rect_xstart = y1 + interset_delta + (width * i)
            mid_point = rect_xstart + width / 2.
            delta = 0.3
            section_mid_point = (y2 + y1) / 2.

            plt.text(section_mid_point, -0.25, 'Trends', fontsize=25, ha='center')
            plt.text(section_mid_point, -0.30, f'{y1}-{y2}', fontsize=25, ha='center')

            # plot a coloured bar
            rect = patches.Rectangle((rect_xstart + delta, 0), width - 2 * delta, mean_trend,
                                     linewidth=0, edgecolor=None, facecolor=colours[i])
            plt.gca().add_patch(rect)
            plt.plot([mid_point, mid_point], [min_trend, max_trend], color='black')

    for i in range(series_count):
        name_index = variables.index(order[i])
        name = names[name_index]
        plt.text(1902, 0.55 - name_index * 0.05, name, fontsize=25, ha='left', color=colours[i])

        # plot the uncertainty range
    plt.ylabel(r'Trend ($\!^\circ\!$C/decade)', labelpad=5)
    plt.yticks(np.arange(-0.2, 0.8, 0.2))
    plt.gca().set_ylim(-0.2, 0.6)

    current_time = f"Created: {datetime.today()}"
    plt.gcf().text(.02, 0.012, current_time[0:28], ha='left',
                   bbox={'facecolor': 'w', 'edgecolor': None})

    plt.gca().set_title(title, pad=45, fontdict={'fontsize': 40}, loc='left')

    plt.savefig(out_dir / image_filename, bbox_inches=Bbox([[0.2, 0], [14.5, 9]]))
    plt.savefig(out_dir / image_filename.replace('png', 'pdf'))
    plt.savefig(out_dir / image_filename.replace('png', 'svg'))
    plt.close('all')

    return caption


def show_premade_image(out_dir: Path, in_all_datasets: List[TimeSeriesAnnual],
                       image_filename: str, title: str,
                       original_filename: str = '', caption: str = ''):
    from climind.config.config import DATA_DIR
    source_dir = DATA_DIR / 'ManagedData' / 'Figures'

    for extension in ['.png', '.svg', '.pdf']:
        source_file = source_dir / original_filename.replace('.png', extension)

        if source_file.exists():
            shutil.copy(source_file, out_dir / image_filename.replace('.png', extension))
        else:
            raise FileNotFoundError(f'{extension} version of file {source_file} does not exist')

    return caption


def daily_sea_ice_plot(out_dir: Path,
                       all_datasets: List[TimeSeriesIrregular],
                       image_filename: str, title: str) -> str:
    final_year = 2026

    variable = all_datasets[0].metadata['variable']

    sns.set(font='Franklin Gothic Book', rc=STANDARD_PARAMETER_SET)

    # Plot annual cycle plot
    plt.figure(figsize=(16, 9))

    col_ext = '#204e96'
    col_all = '#999999'
    col_clim = '#555555'

    start_date, end_date = all_datasets[0].get_start_and_end_dates()

    ds = all_datasets[0]
    ds.fill_daily()
    if variable != "tas":
        ds.df.data = ds.df.data.rolling(5, center=True, min_periods=1).mean()

    climatology, _ = ds.get_climatology(1991, 2020)

    md = ds.metadata
    df = ds.df
    df['climatology'] = climatology

    for year in range(1979, 2026):
        df2 = df[df['year'] == year]
        df3 = df[df['year'] == final_year]

        df2 = df2[~((df2['month'] == 2) & (df2['day'] == 29))]
        df3 = df3[~((df3['month'] == 2) & (df3['day'] == 29))]

        extract = df2.groupby([df2.index.month, df2.index.day]).first()
        extract = extract.data[zip(df3.index.month, df3.index.day)]
        extract.index = df3.index

        plt.plot(extract, color=col_all, linewidth=0.5, alpha=0.5)

    # Annual cycle but strip out last two days from current year to avoid end effects
    plotbit = df[df['year'] == final_year].data[~np.isnan(df[df['year'] == final_year].data)][0:-2]
    plt.plot(plotbit, color=col_ext, linewidth=3)
    plt.plot(df[df['year'] == final_year].climatology, color=col_clim, linewidth=3)

    plt.gca().xaxis.set_major_locator(mdates.MonthLocator(interval=1))
    plt.gca().xaxis.set_major_formatter(mdates.DateFormatter('%b'))

    if variable != "tas":
        plt.gca().set_yticks([0, 5, 10, 15, 20, 25])
        plt.gca().set_ylabel('million km$^2$')
    else:
        plt.gca().set_yticks([-1.5, -1, -0.5, 0.0, 0.5, 1.0, 1.5])
        plt.gca().set_ylabel('degC')

    if md['variable'] == 'arctic_ice':
        inclusion = 'Arctic'
    else:
        inclusion = 'Antarctic'

    if variable != "tas":
        plt.gca().set_title(f'Daily {inclusion} sea-ice extent through the year {start_date.year}-{end_date.year}',
                            pad=35,
                            fontdict={'fontsize': 35},
                            loc='left')
    else:
        plt.gca().set_title(f'Daily surface air temperature anomalies {start_date.year}-{end_date.year}', pad=35,
                            fontdict={'fontsize': 35},
                            loc='left')

    ylim = plt.gca().get_ylim()
    xlim = plt.gca().get_xlim()

    if md['variable'] == 'arctic_ice':
        yloc = ylim[0] + 0.51 * (ylim[1] - ylim[0]) - 0.5
        xloc = xlim[0] + 0.96 * (xlim[1] - xlim[0])
        plt.text(xloc, yloc, '1991-2020\naverage', color=col_clim, fontdict={'fontsize': 18}, ha='left')

        yloc = ylim[0] + 0.5 * (ylim[1] - ylim[0]) - 1
        xloc = xlim[0] + 0.1 * (xlim[1] - xlim[0])
        plt.text(xloc, yloc, '2026 extent', color=col_ext, fontdict={'fontsize': 18})  # red

        yloc = ylim[0] + 0.34 * (ylim[1] - ylim[0])
        xloc = xlim[0] + 0.86 * (xlim[1] - xlim[0])
        plt.text(xloc, yloc, 'All other years', color=col_all, alpha=0.5, fontdict={'fontsize': 18})  # red

        plt.gca().set_ylim(-0.5, 17.5)
    elif md['variable'] == 'antarctic_ice':
        yloc = ylim[0] + 0.268 * (ylim[1] - ylim[0]) - 0.5
        xloc = xlim[0] + 0.96 * (xlim[1] - xlim[0])
        plt.text(xloc, yloc, '1991-2020\naverage', color=col_clim, fontdict={'fontsize': 18}, ha='left')

        yloc = ylim[0] + 0.248 * (ylim[1] - ylim[0])
        xloc = xlim[0] + 0.10 * (xlim[1] - xlim[0])
        plt.text(xloc, yloc, '2026 extent', color=col_ext, fontdict={'fontsize': 18})  # red

        yloc = ylim[0] + 0.543 * (ylim[1] - ylim[0])
        xloc = xlim[0] + 0.900 * (xlim[1] - xlim[0])
        plt.text(xloc, yloc, 'All other years', color=col_all, alpha=0.5, fontdict={'fontsize': 18})  # red

        plt.gca().set_ylim(-0.5, 22)
    elif md['variable'] == 'tas':
        yloc = ylim[0] + 0.268 * (ylim[1] - ylim[0]) - 0.5
        xloc = xlim[0] + 0.96 * (xlim[1] - xlim[0])
        plt.text(xloc, 0, '1991-2020\naverage', color=col_clim, fontdict={'fontsize': 18}, ha='left')

        yloc = ylim[0] + 0.248 * (ylim[1] - ylim[0])
        xloc = xlim[0] + 0.50 * (xlim[1] - xlim[0])
        plt.text(xloc, 0.9, '2026', color=col_ext, fontdict={'fontsize': 18})  # red

        yloc = ylim[0] + 0.543 * (ylim[1] - ylim[0])
        xloc = xlim[0] + 0.960 * (xlim[1] - xlim[0])
        plt.text(xloc, 0.75, 'All other years', color=col_all, alpha=0.5, fontdict={'fontsize': 18}, ha='left')  # red

        plt.gca().set_ylim(-1.0, 1.25)

    sources = [x.metadata['display_name'] for x in all_datasets]
    sources = ', '.join(sources)
    plt.gcf().text(.075, .012, f"Source: {sources}", bbox={'facecolor': 'w', 'edgecolor': None}, fontsize=15)

    plt.savefig(out_dir / image_filename)
    plt.savefig(out_dir / image_filename.replace('.png', '.svg'))
    plt.close()

    caption = (f'Daily {inclusion} sea ice extent throughout the year, {start_date.year}-{end_date.year}. Grey lines '
               f'show individual years. {end_date.year} is highlighted in blue and the 1991-2020 average in black. Data '
               f'are from {md["display_name"]}')

    if md['variable'] == 'tas':
        caption = (
            f'Daily global mean surface temperature throughout the year, {start_date.year}-{end_date.year}. Grey lines '
            f'show individual years. {end_date.year} is highlighted in blue and the 1991-2020 average in black. Data '
            f'are from {md["display_name"]}')

    return caption


def rank_by_dataset(out_dir: Path, all_datasets: List[TimeSeriesMonthly], image_filename: str, title: str,
                    overlay=True, n_months=36) -> str:
    STANDARD_PARAMETER_SET['xtick.bottom'] = False
    STANDARD_PARAMETER_SET['xtick.labelbottom'] = False
    STANDARD_PARAMETER_SET['ytick.left'] = False
    STANDARD_PARAMETER_SET['ytick.labelleft'] = False
    sns.set(font='Franklin Gothic Book', rc=STANDARD_PARAMETER_SET)

    fig = plt.figure(figsize=[16, 6])

    # n_months = 36

    n_time_x = len(all_datasets[4].df.data)

    n_datasets = len(all_datasets)

    plt.plot(np.arange(n_time_x), np.arange(n_time_x), linewidth=0)

    ax = plt.gca()

    first_year = None

    for j, ds in enumerate(all_datasets):
        n_time = len(ds.df.data)
        for i in range(n_time_x - n_months, n_time):

            year = ds.df.year[i]
            month = ds.df.month[i]

            rank = ds.get_rank_from_year_and_month(year, month)

            color = '#ffffff'
            tcolor = '#000000'
            if rank == 1:
                color = '#bb0000'
                tcolor = '#ffffff'
            if rank == 2:
                color = '#fc6f03'
            if rank >= 3 and rank <= 5:
                color = '#fcd703'
            if rank <= 10 and rank > 5:
                color = '#fff9a3'

            coords = np.array([[i, j], [i + 1, j], [i + 1, j + 1], [i, j + 1], [i, j]])
            p = Polygon(coords, color=color)
            ax.add_patch(p)
            if overlay:
                ax.text(i + 0.5, j + 0.5, f'{rank}', ha='center', va='center', color=tcolor, fontsize=24)

            months = ['J', 'F', 'M', 'A', 'M', 'J', 'J', 'A', 'S', 'O', 'N', 'D']
            if j == 4 and overlay:
                ax.text(i + 0.5, -0.4, months[month - 1], ha='center', va='center', fontsize=24, color='black')

            if month == 1 and j == 4:
                if first_year is None:
                    first_year = year
                if n_months <= 60:
                    plt.plot([i, i], [0, n_datasets], linewidth=2, color='black', zorder=99)
                if n_months <= 60 or str(year)[-1] in ['0', '5']:
                    ax.text(i + 0.25, 0 - 1.1, f'{year}', fontsize=24, color='black')

        ax.text(n_time_x - (n_months + 0.5), j + 0.5, ds.metadata['display_name'], ha='right', va='center', fontsize=24,
                color='black')

    plt.plot(
        [n_time_x - n_months, n_time_x, n_time_x, n_time_x - n_months, n_time_x - n_months],
        [0, 0, n_datasets, n_datasets, 0],
        color='black',
        linewidth=4, zorder=99
    )

    if overlay:
        i = n_time_x - (n_months - 1) + 5
        j = n_datasets + 0.25
        coords = np.array([[i, j], [i + 1, j], [i + 1, j + 1], [i, j + 1], [i, j]])
        color = '#bb0000'
        p = Polygon(coords, color=color, clip_on=False)
        ax.add_patch(p)
        if overlay:
            ax.text(i + 0.5, j + 0.5, '1', ha='center', va='center', color='#ffffff', fontsize=24, clip_on=False)
        ax.text(i + 1.2, j + 0.5, 'WARMEST', fontsize=24, color='black', va='center', clip_on=False)

        i = n_time_x - (n_months - 7) + 5
        j = n_datasets + 0.25
        coords = np.array([[i, j], [i + 1, j], [i + 1, j + 1], [i, j + 1], [i, j]])
        color = '#fc6f03'
        p = Polygon(coords, color=color, clip_on=False)
        ax.add_patch(p)
        if overlay:
            ax.text(i + 0.5, j + 0.5, '2', ha='center', va='center', color='#000000', fontsize=24, clip_on=False)
        ax.text(i + 1.2, j + 0.5, '2ND WARMEST', fontsize=24, color='black', va='center', clip_on=False)

        i = n_time_x - (n_months - 15) + 5.5
        j = n_datasets + 0.25
        coords = np.array([[i, j], [i + 1, j], [i + 1, j + 1], [i, j + 1], [i, j]])
        color = '#fcd703'
        p = Polygon(coords, color=color, clip_on=False)
        ax.add_patch(p)
        if overlay:
            ax.text(i + 0.5, j + 0.5, '5', ha='center', va='center', color='#000000', fontsize=24, clip_on=False)
        ax.text(i + 1.2, j + 0.5, 'TOP 5', fontsize=24, color='black', va='center', clip_on=False)

        i = n_time_x - (n_months - 19) + 5.5
        j = n_datasets + 0.25
        coords = np.array([[i, j], [i + 1, j], [i + 1, j + 1], [i, j + 1], [i, j]])
        color = '#fff9a3'
        p = Polygon(coords, color=color, clip_on=False)
        ax.add_patch(p)
        if overlay:
            ax.text(i + 0.5, j + 0.5, '10', ha='center', va='center', color='#000000', fontsize=24, clip_on=False)
        ax.text(i + 1.2, j + 0.5, 'TOP 10', fontsize=24, color='black', va='center', clip_on=False)

    if ds.metadata['variable'] == 'tas':
        ax.text(n_time_x - (n_months + 8.5), n_datasets + 0.3, f'GLOBAL TEMPERATURE\nRANKINGS {first_year}-2026',
                color='#000000', fontsize=32,
                clip_on=False)
    elif ds.metadata['variable'] in ['sst', 'sst6060']:
        ax.text(n_time_x - (n_months + 8.5), n_datasets + 0.3, f'GLOBAL SST\nRANKINGS {first_year}-2026',
                color='#000000', fontsize=32,
                clip_on=False)

    ax.set_ylim(0, n_datasets)
    ax.set_xlim(n_time_x - n_months, n_time_x)

    ax.spines['top'].set_visible(False)
    ax.spines['right'].set_visible(False)
    ax.spines['bottom'].set_visible(False)
    ax.spines['left'].set_visible(False)
    plt.tight_layout()
    plt.savefig(out_dir / image_filename)
    plt.savefig(out_dir / image_filename.replace('.png', '.svg'))
    plt.close()

    return ""


# Maps
def quick_and_dirty_map(dataset: xarray.Dataset, image_filename: Path) -> None:
    """
    Quick and very rough map plotter which plots the last field in an xarray Dataset

    Parameters
    ----------
    dataset: xarray.Dataset
        xarray Dataset to be plotted.
    image_filename: Path
        Path for the output file
    Returns
    -------
    None
    """
    plt.figure()
    proj = ccrs.PlateCarree()
    p = dataset.tas_mean[-1].plot(transform=proj,
                                  subplot_kws={'projection': proj},
                                  levels=[-3, -2, -1, 0, 1, 2, 3])
    p.axes.coastlines()
    plt.title("")
    plt.savefig(image_filename, bbox_inches='tight')
    plt.close('all')


def nice_map(dataset: xarray.Dataset, image_filename: Path, title: str, var: str = 'tas_mean') -> None:
    """
    Plot a nice looking map (relatively speaking) of the last field in an xarray dataset.

    Parameters
    ----------
    dataset: xarray.Dataset
        Data set to be plotted
    image_filename: Path
        Name for output file
    title: str
        Title for the plot
    var: str
        Variabel to plot from the dataset
        Variabel to plot from the dataset

    Returns
    -------
    None
    """
    # This is a pain, but we need to do some magic to convince cartopy that the data
    # are continuous across the dateline
    data = dataset[var]
    lon = dataset.coords['longitude']
    lon_idx = data.dims.index('longitude')
    wrap_data, wrap_lon = add_cyclic_point(data.values, coord=lon, axis=lon_idx)

    plt.figure(figsize=(16, 9))
    proj = ccrs.EqualEarth(central_longitude=0)

    if var == 'pre':
        wmo_levels = [-110, -90, -70, -50, -30, -10, 10, 30, 50, 70, 90, 110]
        wmo_cols = ['#543005', '#8c510a', '#bf812d', '#dfc27d', '#f6e8c3', '#f5f5f5',
                    '#c7eae5', '#80cdc1', '#35978f', '#01665e', '#003c30']
    elif 'precip_quantiles' in var:
        wmo_levels = [0, 0.1, 0.2, 0.8, 0.9, 1]
        wmo_cols = ['#543005', '#bf812d', '#e5e5e5', '#35978f', '#003c30']
    elif var == 'sealevel':
        wmo_levels = [-300, -250, -200, -150, -100, -50, 0, 50, 100, 150, 200, 250, 300]
        wmo_cols = ['#2a0ad9', '#264dff', '#3fa0ff', '#72daff', '#aaf7ff', '#e0ffff',
                    '#ffffbf', '#fee098', '#ffad73', '#f76e5e', '#d82632', '#a50022']
    elif var == 'sealeveltrend':
        wmo_levels = [-10, -9, -8, -7, -6, -5, -4, -3, -2, -1, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
        wmo_cols = ['#1F3562', '#064D97', '#0F6BB1', '#3887BF', '#569ECA', '#82BAD7', '#ACCDEB', '#CADDF1', '#E0EAF9',
                    '#F8F7FC',
                    '#FEF5E9', '#FFE5D0', '#FAD2A6', '#F9B77F', '#F4994E', '#EE7B2B', '#E85F0B', '#CD4511', '#9D3915',
                    '#7F290E']
        # wmo_levels = [-6, -5, -4, -3, -2, -1, 0, 1, 2, 3, 4, 5, 6]
        # wmo_cols = ['#2a0ad9', '#264dff', '#3fa0ff', '#72daff', '#aaf7ff', '#e0ffff',
        #            '#ffffbf', '#fee098', '#ffad73', '#f76e5e', '#d82632', '#a50022']
        # wmo_cols = ['#1F3562', '#064D97', '#0F6BB1', '#57A2CD', '#AECDE8', '#F8F8F8',
        #            '#FEF5E9', '#F9D3A7', '#ED9B55', '#CD4511', '#9F3817', '#7F290E']
    else:
        wmo_levels = [-5, -3, -2, -1, -0.5, -0.25, 0, 0.25, 0.5, 1, 2, 3, 5]
        wmo_cols = ['#2a0ad9', '#264dff', '#3fa0ff', '#72daff', '#aaf7ff', '#e0ffff',
                    '#ffffbf', '#fee098', '#ffad73', '#f76e5e', '#d82632', '#a50022']

    fig = plt.figure(figsize=(16, 9))
    ax = fig.add_subplot(111, projection=proj, aspect='auto')

    p = ax.contourf(wrap_lon, dataset.latitude, wrap_data[-1, :, :],
                    transform=ccrs.PlateCarree(),
                    levels=wmo_levels,
                    colors=wmo_cols,
                    extend='both'
                    )

    cbar = plt.colorbar(p, orientation='horizontal', fraction=0.06, pad=0.04)

    cbar.ax.tick_params(labelsize=15)
    cbar.set_ticks(wmo_levels)
    cbar.set_ticklabels(wmo_levels)
    if var == 'pre':
        cbar.set_label(r'Precipitation difference from 1981-2010 average (mm)', rotation=0, fontsize=15)
    elif 'precip_quantiles' in var:
        cbar.set_label(r'Precipitation quantile based on 1991-2020', rotation=0, fontsize=15)
    elif var == 'sealevel':
        cbar.set_label(r'Sea level difference from long term mean average (mm)', rotation=0, fontsize=15)
    elif var == 'sealeveltrend':
        cbar.set_label(r'Sea level trend (mm/year)', rotation=0, fontsize=15)
    else:
        cbar.set_label(r'Temperature difference from 1981-2010 average ($\degree$C)', rotation=0, fontsize=15)

    p.axes.coastlines()
    p.axes.set_global()

    plt.title(f'{title}', pad=20, fontdict={'fontsize': 20})
    plt.savefig(f'{image_filename}.png')
    plt.savefig(f'{image_filename}.pdf')
    plt.close('all')


def plot_map_by_year_and_month(dataset: GridMonthly, year: int, month: int, image_filename: Path, title: str,
                               var: str = 'tas_mean') -> None:
    """
    Plot map for specified year and month

    Parameters
    ----------
    dataset: GridMonthly
        :class:`.GridMonthly` to be plotted
    year: int
        Year to be plotted
    month: int
        Month in year to be plotted
    image_filename: Path
        Path to output file
    title: str
        Title for the plot
    var: str
        Variable to be plotted

    Returns
    -------
    None
    """
    selection = dataset.df.sel(time=slice(f'{year}-{month:02d}-01',
                                          f'{year}-{month:02d}-28'))

    nice_map(selection, image_filename, title, var=var)


def dashboard_map_pastel(out_dir: Path, all_datasets: List[GridAnnual], image_filename: str, title: str) -> str:
    """
    Plot generic style map for the dashboard. Type must be one of "mean", "rank", or "unc".

    Parameters
    ----------
    out_dir: Path
        Output directory to which the image will be written
    all_datasets: List[GridAnnual]
        List of :class:`.GridAnnual` datasets to be plotted
    image_filename: str
        Filename for output file
    title: str
        Title for the plot
    grid_type: str
        Indicates how the datasets in the input list should be combined, 'mean', 'rank' or 'unc'
    region: list
        four member list specifying the western, eastern, southern, and northern extents of the region to be plotted.

    Returns
    -------
    str
        Caption for the figure
    """
    dataset = process_datasets(all_datasets, 'median')

    last_months = []
    for ds in all_datasets:
        year_month = "-".join(ds.metadata['last_month'].split('-')[0:2])
        last_months.append(f"{ds.metadata['display_name']} to {year_month}")
    ds = all_datasets[-1]

    main_variable_list = list(dataset.df.keys())
    main_variable = main_variable_list[0]

    data = dataset.df[main_variable]
    lon = dataset.df.coords['longitude']
    lon_idx = data.dims.index('longitude')
    wrap_data, wrap_lon = add_cyclic_point(data.values, coord=lon, axis=lon_idx)

    sns.set(STANDARD_PARAMETER_SET)
    plt.figure(figsize=(16, 9))

    proj = ccrs.EqualEarth(central_longitude=0)

    wmo_levels, wmo_cols = get_levels_and_palette('pastel')

    fig = plt.figure(figsize=(16, 9))
    ax = fig.add_subplot(111, projection=proj, aspect='auto')
    p = ax.contourf(wrap_lon, dataset.df.latitude, wrap_data[0, :, :],
                    transform=ccrs.PlateCarree(),
                    levels=wmo_levels,
                    colors=wmo_cols,
                    extend='both'
                    )

    cbar = plt.colorbar(p, orientation='horizontal', fraction=0.06, pad=0.04)

    cbar.ax.tick_params(labelsize=23, color='dimgrey', labelcolor='dimgrey')
    cbar.set_ticks(wmo_levels)
    cbar.set_ticklabels(wmo_levels)

    label_text = f"Temperature difference from " \
                 f"{ds.metadata['climatology_start']}-{ds.metadata['climatology_end']} average ($\\degree$C)"
    cbar.set_label(label_text, rotation=0, fontsize=23, color='dimgrey')

    p.axes.coastlines(color='#777777', linewidth=2)
    p.axes.set_global()

    plt.savefig(out_dir / f'{image_filename}', bbox_inches='tight')
    plt.savefig(out_dir / f'{image_filename}'.replace('.png', '.pdf'), bbox_inches='tight')
    plt.savefig(out_dir / f'{image_filename}'.replace('.png', '.svg'), bbox_inches='tight')
    plt.close('all')

    caption = map_caption_builder(all_datasets, 'mean')

    return caption


def dashboard_map_simplified(out_dir: Path, all_datasets: List[GridAnnual], image_filename: str, title: str,
                             grid_type: str, region: list = None) -> str:
    """
    Plot generic style map for the dashboard. Type must be one of "mean", "rank", or "unc".

    Parameters
    ----------
    out_dir: Path
        Output directory to which the image will be written
    all_datasets: List[GridAnnual]
        List of :class:`.GridAnnual` datasets to be plotted
    image_filename: str
        Filename for output file
    title: str
        Title for the plot
    grid_type: str
        Indicates how the datasets in the input list should be combined, 'mean', 'rank' or 'unc'
    region: list
        four member list specifying the western, eastern, southern, and northern extents of the region to be plotted.

    Returns
    -------
    str
        Caption for the figure
    """
    if grid_type == 'mean' or grid_type == 'rank':
        dataset = process_datasets(all_datasets, 'median')
    elif grid_type == 'unc':
        dataset = process_datasets(all_datasets, 'range')
    elif grid_type == 'single':
        dataset = all_datasets[0]
    else:
        raise RuntimeError(f'Unknown type {grid_type}')

    last_months = []
    for ds in all_datasets:
        year_month = "-".join(ds.metadata['last_month'].split('-')[0:2])
        last_months.append(f"{ds.metadata['display_name']}")
    ds = all_datasets[-1]

    main_variable_list = list(dataset.df.keys())
    main_variable = main_variable_list[0]

    data = dataset.df[main_variable]
    lon = dataset.df.coords['longitude']
    lon_idx = data.dims.index('longitude')
    wrap_data, wrap_lon = add_cyclic_point(data.values, coord=lon, axis=lon_idx)

    plt.figure(figsize=(16, 9))

    if region is not None:
        if region[1] > 180:
            proj = ccrs.PlateCarree(central_longitude=180)
        else:
            proj = ccrs.PlateCarree(central_longitude=0)
    else:
        proj = ccrs.EqualEarth(central_longitude=0)

    if grid_type in ['mean', 'single']:
        wmo_levels, wmo_cols = get_levels_and_palette(main_variable)
    elif grid_type == 'unc':
        wmo_levels = [0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0]
    elif grid_type == 'rank':
        wmo_cols = ["#ffffff", "#feb24c", "#fd8d3c", "#f03b20", "#bd0026"]
        wmo_cols = list(reversed(wmo_cols))
        wmo_levels = [0.5, 1.5, 3.5, 5.5, 10.5, 20.5]

    if main_variable == 'sealeveltrend':
        wmo_levels = [-10, -9, -8, -7, -6, -5, -4, -3, -2, -1, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
        wmo_cols = ['#1F3562', '#064D97', '#0F6BB1', '#3887BF', '#569ECA', '#82BAD7', '#ACCDEB', '#CADDF1', '#E0EAF9',
                    '#F8F7FC',
                    '#FEF5E9', '#FFE5D0', '#FAD2A6', '#F9B77F', '#F4994E', '#EE7B2B', '#E85F0B', '#CD4511', '#9D3915',
                    '#7F290E']
    if 'precip_quantiles' in main_variable:
        wmo_levels = [0, 0.1, 0.2, 0.8, 0.9, 1]
        wmo_cols = ['#543005', '#bf812d', '#e5e5e5', '#35978f', '#003c30']

    fig = plt.figure(figsize=(16, 9))
    ax = fig.add_subplot(111, projection=proj, aspect='auto')
    if 'precip_quantiles' in main_variable or 'precip' in main_variable:
        p = ax.pcolormesh(wrap_lon, dataset.df.latitude, wrap_data[0, :, :],
                          transform=ccrs.PlateCarree(),
                          cmap=ListedColormap(wmo_cols),
                          norm=BoundaryNorm(wmo_levels, len(wmo_cols)),
                          shading='auto'
                          )
    elif grid_type in ['mean', 'rank', 'single']:
        p = ax.contourf(wrap_lon, dataset.df.latitude, wrap_data[0, :, :],
                        transform=ccrs.PlateCarree(),
                        levels=wmo_levels,
                        colors=wmo_cols,
                        extend='both'
                        )
    elif grid_type == 'unc':
        p = ax.contourf(wrap_lon, dataset.df.latitude, wrap_data[0, :, :],
                        transform=ccrs.PlateCarree(),
                        levels=wmo_levels,
                        cmap='YlGnBu',
                        extend='max'
                        )

    if 'precip_quantiles' not in main_variable:
        cbar = plt.colorbar(p, orientation='horizontal', fraction=0.06, pad=0.04)
        cbar.ax.tick_params(labelsize=25)
        cbar.set_ticks(wmo_levels)
        cbar.set_ticklabels(wmo_levels)
    else:
        cbar = plt.colorbar(p, orientation='horizontal', fraction=0.06, pad=0.04)
        cbar.ax.get_xaxis().set_ticks([])
        for j, lab in enumerate(['Very dry\n<10%', 'Dry\n<20%', '', 'Wet\n>80%', 'Very wet\n>90%']):
            cbar.ax.text(0.1 + j * 0.2, -0.85, lab, ha='center', va='center', color=wmo_cols[j], fontsize=25)
        cbar.ax.get_xaxis().labelpad = 15
        plt.gcf().text(0.5, 0.002, "Relative to precipitation totals from 1991 to 2020", ha='center', fontsize=25)

    # # Add the datasets used and their last months
    # plt.gcf().text(.05, .002, "Source:" + ",".join(last_months),
    #                bbox={'facecolor': 'w', 'edgecolor': None}, fontsize=25)

    # # Add a Created tag to let people know when it was created
    # current_time = f"Created: {datetime.today()}"
    # plt.gcf().text(.90, .012, current_time[0:28], ha='right',
    #                bbox={'facecolor': 'w', 'edgecolor': None})

    label_text = f"Temperature difference from " \
                 f"{ds.metadata['climatology_start']}-{ds.metadata['climatology_end']} average ($\\degree$C)"
    if grid_type == 'unc':
        label_text = r'Temperature anomaly half-range ($\\degree$C)'
    if main_variable == 'sealeveltrend':
        label_text = r'Sea level trend (mm/year)'
    if 'precip_quantiles' in main_variable:
        label_text = ''
    if main_variable == 'pre':
        label_text = f"Precipitation difference from " \
                     f"{ds.metadata['climatology_start']}-{ds.metadata['climatology_end']} average (mm)"
    cbar.set_label(label_text, rotation=0, fontsize=25)

    p.axes.coastlines()
    if region is not None:
        if region[1] > 180:
            temp_proj = ccrs.PlateCarree()
            p.axes.set_extent(region, crs=temp_proj)
            p.axes.set_aspect('equal')
        else:
            p.axes.set_extent(region, crs=proj)
            p.axes.set_aspect('equal')
    else:
        p.axes.set_global()

    if len(title) < 60:
        plt.title(f'{title}', pad=20, fontdict={'fontsize': 35})
    else:
        plt.title(f'{title}', pad=20, fontdict={'fontsize': 24})

    plt.savefig(out_dir / f'{image_filename}', bbox_inches=Bbox([[1.4, 0], [15.0, 9]]))
    plt.savefig(out_dir / f'{image_filename}'.replace('.png', '.pdf'))
    plt.savefig(out_dir / f'{image_filename}'.replace('.png', '.svg'))
    plt.close('all')

    caption = map_caption_builder(all_datasets, grid_type)

    return caption


def dashboard_map_generic(out_dir: Path, all_datasets: List[GridAnnual], image_filename: str, title: str,
                          grid_type: str, region: list = None) -> str:
    """
    Plot generic style map for the dashboard. Type must be one of "mean", "rank", or "unc".

    Parameters
    ----------
    out_dir: Path
        Output directory to which the image will be written
    all_datasets: List[GridAnnual]
        List of :class:`.GridAnnual` datasets to be plotted
    image_filename: str
        Filename for output file
    title: str
        Title for the plot
    grid_type: str
        Indicates how the datasets in the input list should be combined, 'mean', 'rank' or 'unc'
    region: list
        four member list specifying the western, eastern, southern, and northern extents of the region to be plotted.

    Returns
    -------
    str
        Caption for the figure
    """
    if grid_type == 'mean' or grid_type == 'rank':
        dataset = process_datasets(all_datasets, 'median')
    elif grid_type == 'unc':
        dataset = process_datasets(all_datasets, 'range')
    elif grid_type == 'single':
        dataset = all_datasets[0]
    else:
        raise RuntimeError(f'Unknown type {grid_type}')

    last_months = []
    for ds in all_datasets:
        year_month = "-".join(ds.metadata['last_month'].split('-')[0:2])
        last_months.append(f"{ds.metadata['display_name']} to {year_month}")
    ds = all_datasets[-1]

    main_variable_list = list(dataset.df.keys())
    main_variable = main_variable_list[0]

    data = dataset.df[main_variable]
    lon = dataset.df.coords['longitude']
    lon_idx = data.dims.index('longitude')
    wrap_data, wrap_lon = add_cyclic_point(data.values, coord=lon, axis=lon_idx)

    plt.figure(figsize=(16, 9))

    if region is not None:
        if region[1] > 180:
            proj = ccrs.PlateCarree(central_longitude=180)
        else:
            proj = ccrs.PlateCarree(central_longitude=0)
    else:
        proj = ccrs.EqualEarth(central_longitude=0)

    if grid_type in ['mean', 'single']:
        wmo_levels, wmo_cols = get_levels_and_palette(main_variable)
    elif grid_type == 'unc':
        wmo_levels = [0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0]
    elif grid_type == 'rank':
        wmo_cols = ["#08519c", "#6baed6", "#bdd7e7", "#eff3ff",
                    "#ffffff",
                    "#feb24c", "#fd8d3c", "#f03b20", "#bd0026"]
        wmo_cols = list(reversed(wmo_cols))
        wmo_levels = [0.5, 1.51, 3.51, 5.51, 10.51, 37.49, 42.49, 44.49, 46.49, 47.5]

    if main_variable == 'sealeveltrend':
        wmo_levels = [-10, -9, -8, -7, -6, -5, -4, -3, -2, -1, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
        wmo_cols = ['#1F3562', '#064D97', '#0F6BB1', '#3887BF', '#569ECA', '#82BAD7', '#ACCDEB', '#CADDF1', '#E0EAF9',
                    '#F8F7FC',
                    '#FEF5E9', '#FFE5D0', '#FAD2A6', '#F9B77F', '#F4994E', '#EE7B2B', '#E85F0B', '#CD4511', '#9D3915',
                    '#7F290E']
        # wmo_levels = [-6, -5, -4, -3, -2, -1, 0, 1, 2, 3, 4, 5, 6]
        # wmo_cols = ['#2a0ad9', '#264dff', '#3fa0ff', '#72daff', '#aaf7ff', '#e0ffff',
        #            '#ffffbf', '#fee098', '#ffad73', '#f76e5e', '#d82632', '#a50022']
        # wmo_cols = ['#1F3562', '#064D97', '#0F6BB1', '#57A2CD', '#AECDE8', '#F8F8F8',
        #            '#FEF5E9', '#F9D3A7', '#ED9B55', '#CD4511', '#9D3915', '#7F290E']
    if 'precip_quantiles' in main_variable:
        wmo_levels = [0, 0.1, 0.2, 0.8, 0.9, 1]
        wmo_cols = ['#543005', '#bf812d', '#e5e5e5', '#35978f', '#003c30']

    fig = plt.figure(figsize=(16, 9))
    ax = fig.add_subplot(111, projection=proj, aspect='auto')
    if 'precip_quantiles' in main_variable or 'precip' in main_variable:
        p = ax.pcolormesh(wrap_lon, dataset.df.latitude, wrap_data[0, :, :],
                          transform=ccrs.PlateCarree(),
                          cmap=ListedColormap(wmo_cols),
                          norm=BoundaryNorm(wmo_levels, len(wmo_cols)),
                          shading='auto'
                          )
    elif grid_type in ['mean', 'rank', 'single']:
        p = ax.contourf(wrap_lon, dataset.df.latitude, wrap_data[0, :, :],
                        transform=ccrs.PlateCarree(),
                        levels=wmo_levels,
                        colors=wmo_cols,
                        extend='both'
                        )
    elif grid_type == 'unc':
        p = ax.contourf(wrap_lon, dataset.df.latitude, wrap_data[0, :, :],
                        transform=ccrs.PlateCarree(),
                        levels=wmo_levels,
                        cmap='YlGnBu',
                        extend='max'
                        )

    cbar = plt.colorbar(p, orientation='horizontal', fraction=0.06, pad=0.04)

    if grid_type == 'rank':
        cbar.ax.tick_params(labelsize=12)
        cbar.set_ticks([1, 2.5, 4.5, 8, 40, 43.5, 45.5, 47])
        cbar.set_ticklabels(["HOTTEST", "TOP 3", "TOP 5", "TOP 10", "BOTTOM 10", "BOTTOM 5", "BOTTOM 3", "COLDEST"])
    else:
        cbar.ax.tick_params(labelsize=25)
        cbar.set_ticks(wmo_levels)
        cbar.set_ticklabels(wmo_levels)

    # Add the datasets used and their last months
    plt.gcf().text(.075, .012, "\n".join(last_months), bbox={'facecolor': 'w', 'edgecolor': None}, fontsize=10)

    # Add a Created tag to let people know when it was created
    current_time = f"Created: {datetime.today()}"
    plt.gcf().text(.930, .012, current_time[0:28], ha='right', bbox={'facecolor': 'w', 'edgecolor': None})

    label_text = f"Temperature difference from " \
                 f"{ds.metadata['climatology_start']}-{ds.metadata['climatology_end']} average ($\degree$C)"
    if grid_type == 'rank':
        label_text = r'Ranking group in period 1979-2025'
    if grid_type == 'unc':
        label_text = r'Temperature anomaly half-range ($\degree$C)'
    if main_variable == 'sealeveltrend':
        label_text = r'Sea level trend (mm/year)'
    if 'precip_quantiles' in main_variable:
        label_text = r'Precipitation quantile relative to 1991-2020'
    cbar.set_label(label_text, rotation=0, fontsize=25)

    p.axes.coastlines()
    if region is not None:
        if region[1] > 180:
            temp_proj = ccrs.PlateCarree()
            p.axes.set_extent(region, crs=temp_proj)
            p.axes.set_aspect('equal')
        else:
            p.axes.set_extent(region, crs=proj)
            p.axes.set_aspect('equal')
    else:
        p.axes.set_global()

    plt.title(f'{title}', pad=20, fontdict={'fontsize': 35})
    plt.savefig(out_dir / f'{image_filename}')
    plt.savefig(out_dir / f'{image_filename}'.replace('.png', '.pdf'))
    plt.savefig(out_dir / f'{image_filename}'.replace('.png', '.svg'))
    plt.close('all')

    caption = map_caption_builder(all_datasets, grid_type)

    return caption


def dashboard_map_single(out_dir: Path, all_datasets: List[GridAnnual], image_filename: str, title: str) -> str:
    return dashboard_map_simplified(out_dir, all_datasets, image_filename, title, 'single')


def dashboard_map(out_dir: Path, all_datasets: List[GridAnnual], image_filename: str, title: str) -> str:
    return dashboard_map_generic(out_dir, all_datasets, image_filename, title, 'mean')


def dashboard_uncertainty_map(out_dir: Path, all_datasets: List[GridAnnual], image_filename: str, title: str) -> str:
    return dashboard_map_generic(out_dir, all_datasets, image_filename, title, 'unc')


def dashboard_rank_map(out_dir: Path, all_datasets: List[GridAnnual], image_filename: str, title: str) -> str:
    return dashboard_map_generic(out_dir, all_datasets, image_filename, title, 'rank')


def regional_dashboard_map(out_dir: Path, all_datasets: List[GridAnnual], image_filename: str, title: str,
                           west=None, east=None, south=None, north=None) -> str:
    region_extents = [west, east, south, north]
    return dashboard_map_generic(out_dir, all_datasets, image_filename, title, 'mean', region=region_extents)


def regional_dashboard_map_single(out_dir: Path, all_datasets: List[GridAnnual], image_filename: str, title: str,
                                  west=None, east=None, south=None, north=None) -> str:
    region_extents = [west, east, south, north]
    return dashboard_map_generic(out_dir, all_datasets, image_filename, title, 'single', region=region_extents)


def regional_dashboard_uncertainty_map(out_dir: Path, all_datasets: List[GridAnnual], image_filename: str, title: str,
                                       west=None, east=None, south=None, north=None) -> str:
    region_extents = [west, east, south, north]
    return dashboard_map_generic(out_dir, all_datasets, image_filename, title, 'unc', region=region_extents)


# Miscellany
def wave_plot(out_dir: Path, dataset: TimeSeriesMonthly, image_filename) -> None:
    """
    Wave plot with month on the x-axis from January to December and each year shown as a separate line
    showing the cumulative average for the year-to-date for that year.

    Parameters
    ----------
    out_dir: Path
        Path to the directory to which the image will be written.
    dataset: TimeSeriesMonthly
        :class:`.TimeSeriesMonthly` to plot.
    image_filename: str
        Name of the image file to be written.

    Returns
    -------
    None
    """
    first_year, last_year = dataset.get_first_and_last_year()

    plt.figure(figsize=[9, 9])

    df = copy.deepcopy(dataset.df)
    df = df[df['year'] >= last_year]
    df = df[df['year'] <= last_year]
    df = df.reset_index()
    n_months_last_year = len(df)

    all_accumulators = np.zeros((12, last_year - first_year))

    for year in range(first_year, last_year + 1):
        df = copy.deepcopy(dataset.df)
        df = df[df['year'] >= year]
        df = df[df['year'] <= year]
        df = df.reset_index()

        accumulator = accumulate(df['data'])
        n_months = len(df)

        if year < last_year and n_months == 12:
            all_accumulators[:, year - first_year] = accumulator - accumulator[n_months_last_year - 1]

        colour = 'lightgrey'
        lthk = 1
        if year >= 2015:
            colour = 'dodgerblue'  # 'indianred'
            lthk = 2
        if year == last_year:
            all_accumulators = all_accumulators + accumulator[n_months_last_year - 1]
            for y2 in range(1950, last_year):
                colour = 'orange'
                zod = -5
                if y2 in [1982, 1986, 1994, 1997, 2002, 2004, 2006, 2009, 2015, 2018, 1972, 1965, 1963, 1976, 2014,
                          1979]:
                    colour = 'darkred'
                    zod = -1
                plt.plot(range(n_months_last_year, 13), all_accumulators[n_months_last_year - 1:, y2 - first_year],
                         color=colour, linewidth=2, zorder=zod)
            colour = 'darkred'
            lthk = 3

        plt.plot(range(1, n_months + 1), accumulator, color=colour, linewidth=lthk)

    plt.gca().set_xlabel('Month')
    plt.gca().set_ylabel(FANCY_UNITS['degC'])
    plt.gca().set_ylim(0.20, 1.00)
    plt.xticks(np.arange(1, 13, 1))
    plt.title(dataset.metadata['display_name'])

    plt.savefig(out_dir / image_filename)
    plt.close('all')


def wave_multiple_plot(out_dir: Path, all_datasets: List[TimeSeriesMonthly], image_filename, title) -> None:
    """
    Wave plot with month on the x-axis from January to December and each year shown as a separate line
    showing the cumulative average for the year-to-date for that year.

    Parameters
    ----------
    out_dir: Path
        Path to the directory to which the image will be written.
    dataset: List[TimeSeriesMonthly]
        :class:`.TimeSeriesMonthly` to plot.
    image_filename: str
        Name of the image file to be written.

    Returns
    -------
    None
    """

    plt.figure(figsize=[16, 9])

    for dataset in all_datasets:
        first_year, last_year = dataset.get_first_and_last_year()

        df = copy.deepcopy(dataset.df)
        df = df[df['year'] >= last_year]
        df = df[df['year'] <= last_year]
        df = df.reset_index()
        n_months_last_year = len(df)

        all_accumulators = np.zeros((12, last_year - first_year))

        for year in range(first_year, last_year + 1):
            df = copy.deepcopy(dataset.df)
            df = df[df['year'] >= year]
            df = df[df['year'] <= year]
            df = df.reset_index()

            accumulator = accumulate(df['data'])
            n_months = len(df)

            if year < last_year and n_months == 12:
                all_accumulators[:, year - first_year] = accumulator - accumulator[n_months_last_year - 1]

            if year not in [2016, 2023, 2024, 2025]:
                colour = '#aaaaaa'
                lthk = 1
            if year in [2016, 2023, 2024, 2025]:
                colour = '#41b6c4'
                lthk = 2

            if year == last_year and year > 2025:
                all_accumulators = all_accumulators + accumulator[n_months_last_year - 1]
                for y2 in range(1950, last_year):
                    colour = 'orange'
                    zod = -5
                    if y2 in [1982, 1986, 1994, 1997, 2002, 2004, 2006, 2009, 2015, 2018, 1972, 1965, 1963, 1976, 2014,
                              1979]:
                        colour = 'darkred'
                        zod = -1
                    if n_months > 8:
                        pass
                        # plt.plot(range(n_months_last_year, 13),
                        #          all_accumulators[n_months_last_year - 1:, y2 - first_year],
                        #          color=colour, linewidth=2, zorder=zod, alpha=0.2)
                colour = 'darkred'
                lthk = 3

            plt.plot(range(1, n_months + 1), accumulator, color=colour, linewidth=lthk, zorder=year)

    # Draw 1.5C line
    plt.plot([1, 12], [1.5 - 0.69, 1.5 - 0.69], color='black', linewidth=2)
    plt.fill_between([1, 12], [1.5 - 0.54, 1.5 - 0.54], [1.5 - 0.79, 1.5 - 0.79], color='green', alpha=0.2)
    plt.gcf().text(0.86, 0.76, r"~1.5$\!^\circ\!$C range", color='darkgreen', fontsize=20, ha='right', alpha=0.8)

    import matplotlib.patheffects as PathEffects
    peb = PathEffects.withStroke(linewidth=1.5, foreground="#555555")

    plt.gcf().text(0.87, 0.41, '2016', fontsize=30, color='#41b6c4')
    plt.gcf().text(0.87, 0.58, '2023', fontsize=30, color='#41b6c4')
    plt.gcf().text(0.87, 0.70, '2024', fontsize=30, color='#41b6c4')
    plt.gcf().text(0.87, 0.53, '2025', fontsize=30, color='#41b6c4')
    plt.gcf().text(0.20, 0.82, '2026', fontsize=30, color='darkred')

    plt.gcf().text(0.54, 0.200, 'Other years', fontsize=30, color='#aaaaaa', ha='center', path_effects=[peb])

    plt.gca().set_xlabel('Average from January to Month')
    plt.gca().set_ylabel(f"{FANCY_UNITS['degC']} difference from 1981-2010")
    plt.gca().set_ylim(0.30, 1.05)
    plt.xticks(np.arange(1, 13, 1),
               ['J', 'F', 'M', 'A', 'M', 'J', 'J', 'A', 'S', 'O', 'N', 'D'])
    plt.title('Year-to-date Global Temperature Anomalies 1850-2025', fontsize=25, y=0.95)

    plt.gcf().text(.075, .012,
                   "With HadCRUT5, NOAAGlobalTemp v6, GISTEMP, Berkeley Earth, ERA5, JRA-3Q",
                   bbox={'facecolor': 'w', 'edgecolor': None}, fontsize=8)

    # plt.gcf().text(.90, .012, 'by @micefearboggis', ha='right', bbox={'facecolor': 'w', 'edgecolor': None})

    plt.savefig(out_dir / image_filename, bbox_inches='tight', pad_inches=0.2)
    plt.savefig(out_dir / image_filename.replace('.png', '.svg'), bbox_inches='tight', pad_inches=0.2)
    plt.savefig(out_dir / image_filename.replace('.png', '.pdf'), bbox_inches='tight', pad_inches=0.2)
    plt.close('all')

    return ''


def rising_tide_plot(out_dir: Path, dataset: TimeSeriesMonthly, image_filename) -> None:
    """
    Rising tide plot with month on the x-axis from January to December and each year shown as a separate line
    showing the monthly averages that year.

    Parameters
    ----------
    out_dir: Path
        Path to the directory to which the image will be written.
    dataset: TimeSeriesMonthly
        :class:`.TimeSeriesMonthly` to plot.
    image_filename: str
        Name of the image file to be written.

    Returns
    -------
    None
    """
    first_year, last_year = dataset.get_first_and_last_year()

    sns.set(font='Franklin Gothic Book', rc=STANDARD_PARAMETER_SET)

    plt.figure(figsize=[9, 9])

    df = copy.deepcopy(dataset.df)
    df = df[df['year'] >= last_year]
    df = df[df['year'] <= last_year]
    df = df.reset_index()

    for year in range(first_year, last_year + 1):
        df = copy.deepcopy(dataset.df)
        df = df[df['year'] >= year]
        df = df[df['year'] <= year]
        df = df.reset_index()

        accumulator = df['data']
        n_months = len(df)

        colour = 'lightgrey'
        lthk = 1
        if year in [2016, 1998, 1983, 1973, 1966]:
            colour = 'dodgerblue'
            lthk = 2
        if year == last_year:
            colour = 'darkred'
            lthk = 3

        plt.plot(range(1, n_months + 1), accumulator, color=colour, linewidth=lthk)

    plt.gca().set_xlabel('Month')
    plt.gca().set_ylabel(FANCY_UNITS['degC'])
    plt.gca().set_ylim(-1.5, 1.5)
    plt.xticks(np.arange(1, 13, 1),
               ['J', 'F', 'M', 'A', 'M', 'J', 'J', 'A', 'S', 'O', 'N', 'D'])
    plt.title(dataset.metadata['display_name'], fontsize=20)

    plt.savefig(out_dir / image_filename)
    plt.close('all')


def rising_tide_multiple_plot(out_dir: Path, all_datasets: List[TimeSeriesMonthly], image_filename, title) -> None:
    """
    Rising tide plot with month on the x-axis from January to December and each year shown as a separate line
    showing the monthly averages that year.

    Parameters
    ----------
    out_dir: Path
        Path to the directory to which the image will be written.
    dataset: TimeSeriesMonthly
        :class:`.TimeSeriesMonthly` to plot.
    image_filename: str
        Name of the image file to be written.

    Returns
    -------
    None
    """

    sns.set(font='Franklin Gothic Book', rc=STANDARD_PARAMETER_SET)

    plt.figure(figsize=[16, 9])

    for dataset in all_datasets:
        first_year, last_year = dataset.get_first_and_last_year()
        for year in range(first_year, last_year + 1):
            df = copy.deepcopy(dataset.df)
            df = df[df['year'] >= year]
            df = df[df['year'] <= year]
            df = df.reset_index()

            accumulator = df['data']
            n_months = len(df)

            colours = ['#ffffcc', '#c7e9b4', '#7fcdbb', '#41b6c4', '#1d91c0', '#225ea8', '#0c2c84']

            if year < 1970:
                cindex = 0
            if year >= 1970 and year < 1980:
                cindex = 1
            if year >= 1980 and year < 1990:
                cindex = 2
            if year >= 1990 and year < 2000:
                cindex = 3
            if year >= 2000 and year < 2010:
                cindex = 4
            if year >= 2010 and year < 2020:
                cindex = 5
            if year >= 2020:
                cindex = 6

            colour = colours[cindex]

            lthk = 1
            if all_datasets[0].metadata['variable'] in ["oni", "roni", "nino34"]:
                colour = 'lightgrey'
                lthk = 1
            if year >= 2026:
                colour = 'darkred'
                lthk = 6
            # if year == last_year:
            #     colour = 'darkred'
            #     lthk = 3

            plt.plot(range(1, n_months + 1), accumulator, color=colour, linewidth=lthk, zorder=year)

    if all_datasets[0].metadata['variable'] == "nino34":
        # Month, Beijing, CMCC, ECMWF, Exeter, Melbourne, Montreal, Offenbach, Pune, Seoul, Tokyo, Toulouse, Washington, MME
        all_forecasts = np.array(
            [
                [3.601, 3.431, 3.564, 3.192, 3.840, 3.461, 3.558, 4.023, 3.256, 3.279, 3.540, 2.813, 3.463],
                [3.905, 3.962, 3.836, 3.365, 4.087, 3.829, 3.807, 4.587, 3.391, 3.635, 3.819, 3.315, 3.795],
                [3.958, 4.354, 3.961, 3.324, 4.020, 3.911, 4.055, 4.811, 3.365, 3.724, 3.730, 2.943, 3.846],
                [3.781, 4.495, 3.877, 3.177, 3.582, 3.657, 3.996, 4.429, 3.075, 3.705, 3.351, 2.363, 3.624],
                [3.711, 4.222, 3.666, 2.708, 3.011, 3.190, 3.834, 3.966, 2.503, 3.533, 2.531, 1.899, 3.231],
                [3.505, np.nan, np.nan, np.nan, np.nan, 2.592, np.nan, 3.171, 1.958, 3.065, np.nan, 1.371, 2.610]
            ]
        )

        for i in range(13):
            flwd = 0.75
            falf = 0.5
            if i == 12:
                flwd = 4
                falf = 1
            plt.plot(np.arange(10, 16), all_forecasts[:, i], color='royalblue', linewidth=flwd, alpha=falf)

        plt.fill_between([10, 11, 12], [3.5 - 0.6, 3.8 - 0.6, 3.9 - 1.0], [3.5 + 0.6, 3.8 + 0.6, 3.9 + 1.0],
                         color='royalblue', alpha=0.5, edgecolor=None)
        plt.fill_between([10, 11, 12], [3.5 - 0.3, 3.8 - 0.3, 3.9 - 0.5], [3.5 + 0.3, 3.8 + 0.3, 3.9 + 0.5],
                         color='royalblue', alpha=0.5, edgecolor=None)
        # plt.plot([10, 11, 12], [3.5, 3.8, 3.9], color='royalblue', linewidth=4)

    plt.gca().set_xlabel('Month')
    if all_datasets[0].metadata['variable'] not in ["oni", "roni", "nino34"]:
        plt.gca().set_ylabel(f"{FANCY_UNITS['degC']} difference from 1981-2010")

    if all_datasets[0].metadata['variable'] in ["oni", "roni"]:
        plt.gca().set_ylim(-2.5, 3.0)
    elif all_datasets[0].metadata['variable'] in ["nino34"]:
        plt.gca().set_ylim(-2.5, 5.1)
    elif all_datasets[0].metadata['variable'] in ["sst"]:
        plt.gca().set_ylim(-0.2, 0.9)
    else:
        plt.gca().set_ylim(-1.5, 1.7)

    plt.xticks(np.arange(1, 13, 1),
               ['J', 'F', 'M', 'A', 'M', 'J', 'J', 'A', 'S', 'O', 'N', 'D'])
    if all_datasets[0].metadata['variable'] == "roni":
        plt.title('Monthly Relative Oceanic Nino Index 1950-2026', fontsize=25, y=0.95)
    elif all_datasets[0].metadata['variable'] == "oni":
        plt.title('Monthly Oceanic Nino Index 1950-2026', fontsize=25, y=0.95)
    elif all_datasets[0].metadata['variable'] == "nino34":
        plt.title('Monthly Nino 3.4 Index 1850-2026', fontsize=35, y=1.05, loc='left')
    elif all_datasets[0].metadata['variable'] == "sst":
        plt.title('Monthly Global SST Anomalies 1850-2026', fontsize=25, y=0.95)
    else:
        plt.title('Monthly Global Temperature Anomalies 1850-2026', fontsize=25, y=0.95)

    import matplotlib.patheffects as PathEffects

    pew = PathEffects.withStroke(linewidth=1.5, foreground="w")
    peb = PathEffects.withStroke(linewidth=1.5, foreground="b")
    if all_datasets[0].metadata['variable'] not in ["oni", "roni", "sst", "nino34"]:
        plt.gcf().text(0.52, 0.31, '1850-1969', color=colours[0], fontsize=30, ha='center', path_effects=[peb])
        plt.gcf().text(0.52, 0.40, '1970s', color=colours[1], fontsize=30, ha='center', path_effects=[peb])
        plt.gcf().text(0.52, 0.46, '1980s', color=colours[2], fontsize=30, ha='center', path_effects=[peb])
        plt.gcf().text(0.52, 0.50, '1990s', color=colours[3], fontsize=30, ha='center', path_effects=[peb])
        plt.gcf().text(0.52, 0.55, '2000s', color=colours[4], fontsize=30, ha='center', path_effects=[pew])
        plt.gcf().text(0.52, 0.59, '2010s', color=colours[5], fontsize=30, ha='center', path_effects=[pew])
        plt.gcf().text(0.52, 0.67, '2020s', color=colours[6], fontsize=30, ha='center', path_effects=[pew])

        plt.gcf().text(0.42, 0.78, '2026', color='darkred', fontsize=30, ha='center', path_effects=[pew])

    sources = [x.metadata['display_name'] for x in all_datasets]
    sources = ', '.join(sources)

    plt.gcf().text(.075, .012, f"With {sources}", bbox={'facecolor': 'w', 'edgecolor': None}, fontsize=8)

    # plt.gcf().text(.90, .012, 'by @micefearboggis', ha='right', bbox={'facecolor': 'w', 'edgecolor': None})

    plt.savefig(out_dir / image_filename, bbox_inches='tight', pad_inches=0.2)
    plt.savefig(out_dir / image_filename.replace('.png', '.svg'), bbox_inches='tight', pad_inches=0.2)
    plt.close('all')

    return ''


def rising_tide_forecast_plot(out_dir: Path, all_datasets: List[TimeSeriesMonthly], image_filename, title) -> None:
    """
    Rising tide plot with month on the x-axis from January to December and each year shown as a separate line
    showing the monthly averages that year.

    Parameters
    ----------
    out_dir: Path
        Path to the directory to which the image will be written.
    dataset: TimeSeriesMonthly
        :class:`.TimeSeriesMonthly` to plot.
    image_filename: str
        Name of the image file to be written.

    Returns
    -------
    None
    """

    sns.set(font='Franklin Gothic Book', rc=STANDARD_PARAMETER_SET)

    plt.figure(figsize=[16, 9])

    for dataset in all_datasets:
        first_year, last_year = dataset.get_first_and_last_year()
        for year in range(first_year, last_year + 1):
            df = copy.deepcopy(dataset.df)
            df = df[df['year'] >= year]
            df = df[df['year'] <= year + 1]
            df = df.reset_index()

            accumulator = df['data']
            n_months = len(df)

            colours = ['#ffffcc', '#c7e9b4', '#7fcdbb', '#41b6c4', '#1d91c0', '#225ea8', '#0c2c84']

            if year < 1970:
                cindex = 0
            if year >= 1970 and year < 1980:
                cindex = 1
            if year >= 1980 and year < 1990:
                cindex = 2
            if year >= 1990 and year < 2000:
                cindex = 3
            if year >= 2000 and year < 2010:
                cindex = 4
            if year >= 2010 and year < 2020:
                cindex = 5
            if year >= 2020:
                cindex = 6

            colour = colours[cindex]

            lstyle = 'solid'
            lthk = 1
            zord = 1
            if all_datasets[0].metadata['variable'] in ["oni", "roni", "nino34", "nino4", "nino3", "nino12"]:
                colour = 'lightgrey'
                lthk = 1
            if year >= 2026:
                colour = '#204e96'  # 'darkred'
                lthk = 6
                zord = 99
                plt.text(6.5, accumulator.values[-1], "Observed\n2026", color=colour, fontsize=30, ha='center',
                         va='bottom')
            if year == 1997:
                colour = '#f5a729'  # '#1b9e77'  # greeny
                lstyle = 'solid'
                lthk = 3
                zord = 99
                plt.text(24.25, accumulator.values[-1], "1997/98", color=colour, fontsize=30, ha='left', va='center')
            if year == 2015:
                colour = '#f5a729'  # '#d95f02'  # reddy
                lstyle = 'dashed'
                lthk = 3
                zord = 99
                plt.text(24.25, accumulator.values[-1], "2015/16", color=colour, fontsize=30, ha='left', va='center')
            if year == 1982:
                colour = '#f5a729'  # '#7570b3'  # purpley
                lstyle = 'dotted'
                lthk = 3
                zord = 99
                plt.text(24.25, accumulator.values[-1], "1982/83", color=colour, fontsize=30, ha='left', va='center')
            if year == 1877:
                colour = '#f5a729'  # '#33a02c'
                lthk = 3
                zord = 99

            if n_months != 12:
                plt.plot(range(1, n_months + 1), accumulator, color=colour, linewidth=lthk, zorder=zord,
                         linestyle=lstyle)

    if all_datasets[0].metadata['variable'] in ["nino34", "nino3", "nino4", "nino12"]:
        # Month, Beijing, CMCC, ECMWF, Exeter, Melbourne, Montreal, Offenbach, Pune, Seoul, Tokyo, Toulouse, Washington, MME

        onetwo_forecast = np.array(
            [
                [np.nan, 5.108, 4.923, 4.844, 5.258, 3.777, 2.423, 4.310, 4.844, 4.881, 3.936, 3.518, 4.347],
                [np.nan, 4.851, 4.652, 4.507, 5.332, 3.557, 2.418, 4.569, 4.419, 4.619, 3.827, 3.287, 4.185],
                [np.nan, 4.307, 4.175, 3.759, 4.828, 3.143, 2.002, 4.368, 3.569, 4.137, 3.678, 3.099, 3.733],
                [np.nan, 3.618, 3.578, 2.802, 3.743, 2.412, 1.427, 3.844, 2.883, 3.525, 3.366, 2.493, 3.063],
                [np.nan, 3.942, 3.579, 2.788, 3.364, 2.075, 1.348, 3.481, 2.922, 3.178, 3.332, 2.114, 2.920],
                [np.nan, np.nan, np.nan, np.nan, np.nan, 2.304, np.nan, 2.973, 3.853, 3.347, np.nan, 1.852, 2.866]
            ]
        )
        three_forecast = np.array(
            [
                [np.nan, 4.276, 4.398, 4.219, 4.701, 4.246, 3.498, 4.649, 4.162, 4.290, 4.311, 3.359, 4.192],
                [np.nan, 4.496, 4.565, 4.296, 4.921, 4.327, 3.651, 5.214, 4.240, 4.555, 4.377, 3.482, 4.375],
                [np.nan, 4.368, 4.459, 3.940, 4.630, 3.986, 3.602, 5.273, 3.828, 4.557, 4.009, 3.247, 4.173],
                [np.nan, 3.909, 4.089, 3.205, 3.746, 3.415, 3.568, 4.923, 3.148, 4.304, 3.253, 2.859, 3.674],
                [np.nan, 3.691, 3.710, 2.726, 3.040, 2.943, 3.427, 4.185, 2.625, 3.874, 2.378, 2.160, 3.160],
                [np.nan, np.nan, np.nan, np.nan, np.nan, 2.586, np.nan, 3.801, 2.278, 3.570, np.nan, 1.506, 2.748]
            ]
        )

        four_forecast = np.array(
            [
                [np.nan, 2.221, 2.038, 1.568, 1.949, 1.727, 2.001, 1.626, 1.518, 1.728, 1.960, 0.751, 1.735],
                [np.nan, 2.500, 2.167, 1.600, 1.843, 1.772, 2.018, 1.762, 1.574, 1.848, 1.856, 0.813, 1.795],
                [np.nan, 2.701, 2.184, 1.587, 1.786, 1.720, 2.045, 1.385, 1.538, 1.826, 1.517, 0.459, 1.704],
                [np.nan, 2.679, 2.156, 1.534, 1.749, 1.724, 1.881, 1.267, 1.408, 1.754, 1.334, 0.254, 1.613],
                [np.nan, 2.364, 2.056, 1.259, 1.588, 1.517, 1.671, 1.290, 1.243, 1.580, 1.151, 0.149, 1.443],
                [np.nan, np.nan, np.nan, np.nan, np.nan, 1.222, np.nan, 1.423, 1.086, 1.387, np.nan, 0.125, 1.048]
            ]
        )

        january_forecasts = np.array(
            [
                [0.065, -0.186, -0.066, -0.190, 0.007, -0.217, -0.463, 0.098, -0.002, 0.017, -0.578, -0.139, -0.138],
                [0.088, 0.221, 0.291, 0.211, 0.494, -0.017, -0.293, 0.738, 0.348, 0.337, -0.331, 0.127, 0.184],
                [0.160, 0.454, 0.620, 0.494, 0.705, 0.093, -0.057, 1.017, 0.615, 0.614, -0.125, 0.359, 0.412],
                [0.245, 0.743, 0.876, 0.755, 0.834, 0.242, 0.232, 1.177, 0.822, 0.820, 0.099, 0.416, 0.605],
                [0.256, 1.121, 1.038, 0.959, 0.987, 0.456, 0.476, 1.236, 1.084, 1.056, 0.406, 0.441, 0.793],
                [0.112, np.nan, np.nan, np.nan, np.nan, 0.659, np.nan, 1.303, 1.354, 1.307, np.nan, 0.644, 0.897]
            ]
        )

        february_forecasts = np.array(
            [
                [0.369, -0.102, 0.230, 0.140, 0.540, 0.316, -0.529, 0.624, 0.345, 0.292, -0.095, 0.404, 0.211],
                [0.467, 0.256, 0.617, 0.506, 0.840, 0.664, -0.355, 1.301, 0.684, 0.642, 0.133, 0.619, 0.531],
                [0.499, 0.589, 0.937, 0.805, 1.192, 0.912, -0.118, 1.719, 1.036, 0.914, 0.377, 0.720, 0.799],
                [0.469, 0.931, 1.119, 1.102, 1.425, 1.070, 0.291, 1.790, 1.368, 1.213, 0.711, 0.804, 1.024],
                [0.419, 1.281, 1.278, 1.410, 1.790, 1.089, 0.543, 1.765, 1.721, 1.592, 0.841, 1.011, 1.228],
                [0.330, np.nan, np.nan, np.nan, np.nan, 1.018, np.nan, 2.012, 2.057, 2.020, np.nan, 1.100, 1.423]
            ]
        )

        march_forecasts = np.array(
            [
                [0.534, 0.279, 0.537, 0.585, 0.843, 0.647, -0.221, 0.720, 0.620, 0.459, 0.329, 0.404, 0.478],
                [0.655, 0.584, 0.953, 0.824, 1.410, 0.908, 0.375, 1.741, 1.054, 0.763, 0.630, 0.804, 0.892],
                [0.817, 0.949, 1.319, 1.179, 1.765, 1.155, 0.878, 2.231, 1.444, 1.144, 1.008, 0.892, 1.232],
                [1.029, 1.318, 1.595, 1.535, 2.185, 1.301, 1.040, 2.497, 1.892, 1.637, 1.294, 1.068, 1.533],
                [1.427, 1.682, 1.892, 1.844, 2.706, 1.335, 1.043, 2.827, 2.306, 2.194, 1.584, 1.194, 1.836],
                [1.682, np.nan, np.nan, np.nan, np.nan, 1.353, np.nan, 3.140, 2.505, 2.517, np.nan, 1.364, 2.094]
            ]
        )

        april_forecasts = np.array(
            [
                [np.nan, 0.675, 0.789, 1.024, 0.952, 1.461, 0.975, 0.296, 1.085, 0.879, 0.757, 0.800, 0.881],
                [np.nan, 0.793, 1.186, 1.368, 1.230, 1.662, 1.240, 0.961, 1.776, 1.224, 1.094, 1.132, 1.242],
                [np.nan, 0.932, 1.605, 1.722, 1.602, 2.108, 1.393, 1.157, 2.348, 1.616, 1.364, 1.455, 1.573],
                [np.nan, 1.171, 2.016, 2.084, 1.933, 2.525, 1.408, 1.118, 2.735, 2.082, 1.687, 1.514, 1.843],
                [np.nan, 1.319, 2.418, 2.355, 2.155, 2.837, 1.390, 0.997, 3.072, 2.339, 1.920, 1.640, 2.040],
                [np.nan, 1.498, np.nan, np.nan, np.nan, np.nan, 1.417, np.nan, 3.630, 2.468, np.nan, 1.815, 2.166]

            ]
        )

        may_forecasts = np.array(
            [
                [1.133, 1.399, 1.489, 1.380, 1.746, 1.405, 1.255, 1.669, 1.495, 1.439, 1.317, 1.510, 1.436],
                [1.304, 1.761, 1.915, 1.741, 2.214, 1.621, 1.417, 2.221, 1.994, 1.902, 1.680, 1.976, 1.812],
                [1.668, 2.272, 2.313, 2.139, 2.669, 1.716, 1.341, 3.035, 2.489, 2.570, 2.086, 2.308, 2.217],
                [2.037, 2.884, 2.612, 2.430, 2.865, 1.719, 1.177, 3.548, 2.756, 3.016, 2.363, 2.415, 2.485],
                [2.323, 3.647, 2.809, 2.444, 3.008, 1.767, 1.212, 4.135, 2.830, 3.199, 2.447, 2.730, 2.713],
                [2.527, np.nan, np.nan, np.nan, np.nan, 1.961, np.nan, 4.637, 2.869, 3.365, np.nan, 2.887, 3.041]

            ]
        )

        june_forecasts = np.array(
            [
                [1.554, 1.766, 2.172, 1.824, 2.279, 1.821, 1.498, 1.991, 2.002, 1.974, 1.753, 1.850, 1.874],
                [1.931, 2.217, 2.757, 2.313, 2.952, 2.069, 1.475, 2.595, 2.581, 2.698, 2.210, 2.496, 2.358],
                [2.238, 2.776, 3.106, 2.633, 3.329, 2.127, 1.314, 3.459, 2.866, 3.160, 2.531, 2.791, 2.694],
                [2.438, 3.372, 3.324, 2.750, 3.527, 2.259, 1.383, 4.157, 2.945, 3.370, 2.674, 3.120, 2.943],
                [2.739, 3.985, 3.548, 2.674, 3.589, 2.519, 1.606, 4.559, 2.997, 3.529, 2.781, 3.340, 3.156],
                [2.786, np.nan, np.nan, np.nan, np.nan, 2.694, np.nan, 4.344, 2.859, 3.611, np.nan, 3.001, 3.216]

            ]
        )

        july_forecasts = np.array(
            [
                [2.814, 2.659, 2.881, 2.496, 2.978, 2.492, 2.512, 2.808, 2.741, 2.761, 2.500, 2.312, 2.663],
                [3.423, 3.203, 3.305, 2.811, 3.354, 2.603, 2.266, 3.779, 2.994, 3.338, 2.867, 3.052, 3.083],
                [3.752, 3.910, 3.550, 2.905, 3.570, 2.748, 2.332, 4.578, 3.056, 3.612, 2.956, 3.408, 3.365],
                [3.849, 4.613, 3.696, 2.954, 3.667, 3.066, 2.623, 4.964, 3.134, 3.718, 3.017, 3.554, 3.571],
                [3.713, 5.087, 3.800, 2.802, 3.619, 3.247, 2.819, 4.876, 3.048, 3.775, 2.898, 3.144, 3.569],
                [3.489, np.nan, np.nan, np.nan, np.nan, 3.146, np.nan, 4.294, 2.723, 3.725, np.nan, 2.433, 3.302]
            ]
        )

        august_forecasts = np.array(
            [
                [3.497, 3.068, 3.346, 3.024, 3.385, 3.057, 2.872, 3.491, 3.134, 3.270, 3.130, 2.801, 3.173],
                [3.903, 3.679, 3.717, 3.160, 3.598, 3.293, 3.030, 4.705, 3.273, 3.676, 3.376, 3.452, 3.572],
                [4.056, 4.339, 3.909, 3.235, 3.651, 3.631, 3.337, 5.180, 3.328, 3.860, 3.538, 3.609, 3.806],
                [3.960, 4.817, 4.020, 3.126, 3.626, 3.737, 3.554, 4.977, 3.235, 3.931, 3.437, 3.199, 3.802],
                [3.735, 4.956, 3.979, 2.900, 3.312, 3.523, 3.368, 4.619, 2.915, 3.865, 3.107, 2.481, 3.563],
                [3.636, np.nan, np.nan, np.nan, np.nan, 3.091, np.nan, 3.754, 2.345, 3.590, np.nan, 1.909, 3.054]

            ]
        )

        september_forecasts = np.array(
            [
                [3.601, 3.431, 3.564, 3.192, 3.840, 3.461, 3.558, 4.023, 3.256, 3.279, 3.540, 2.813, 3.463],
                [3.905, 3.962, 3.836, 3.365, 4.087, 3.829, 3.807, 4.587, 3.391, 3.635, 3.819, 3.315, 3.795],
                [3.958, 4.354, 3.961, 3.324, 4.020, 3.911, 4.055, 4.811, 3.365, 3.724, 3.730, 2.943, 3.846],
                [3.781, 4.495, 3.877, 3.177, 3.582, 3.657, 3.996, 4.429, 3.075, 3.705, 3.351, 2.363, 3.624],
                [3.711, 4.222, 3.666, 2.708, 3.011, 3.190, 3.834, 3.966, 2.503, 3.533, 2.531, 1.899, 3.231],
                [3.505, np.nan, np.nan, np.nan, np.nan, 2.592, np.nan, 3.171, 1.958, 3.065, np.nan, 1.371, 2.610]

            ]
        )

        october_forecasts = np.array(
            [
                [np.nan, 3.694, 3.752, 3.455, 3.930, 3.782, 3.866, 3.974, 3.422, 3.565, 3.868, 2.712, 3.638],
                [np.nan, 3.973, 3.970, 3.498, 3.976, 3.905, 4.186, 4.398, 3.504, 3.763, 3.950, 2.751, 3.807],
                [np.nan, 4.076, 3.955, 3.347, 3.773, 3.694, 4.258, 4.395, 3.333, 3.794, 3.660, 2.242, 3.684],
                [np.nan, 3.817, 3.727, 2.850, 3.187, 3.256, 4.113, 4.156, 2.729, 3.640, 2.930, 1.904, 3.301],
                [np.nan, 3.373, 3.413, 2.222, 2.574, 2.720, 3.805, 3.533, 2.178, 3.163, 1.985, 1.396, 2.760],
                [np.nan, np.nan, np.nan, np.nan, np.nan, 2.249, np.nan, 3.228, 1.790, 2.786, np.nan, 0.933, 2.197]

            ]
        )

        november_forecasts = np.array(
            [
                [np.nan, 3.751, 3.900, 3.526, 3.985, 3.791, 4.221, 4.028, 3.587, 3.609, 4.036, 2.748, 3.744],
                [np.nan, 3.822, 3.932, 3.469, 3.950, 3.661, 4.323, 4.611, 3.538, 3.772, 3.865, 2.537, 3.771],
                [np.nan, 3.496, 3.704, 2.869, 3.320, 3.304, 4.143, 4.528, 2.879, 3.605, 3.249, 2.169, 3.388],
                [np.nan, 3.027, 3.276, 2.193, 2.715, 2.740, 3.748, 3.942, 2.232, 3.135, 2.235, 1.627, 2.806],
                [np.nan, 2.678, 3.061, 1.695, 2.273, 2.255, 3.437, 3.473, 1.847, 2.724, 1.650, 1.160, 2.387],
                [np.nan, np.nan, np.nan, np.nan, np.nan, 1.941, np.nan, 2.928, 1.637, 2.524, np.nan, 0.729, 1.952]
            ]
        )

        plot_fcst = False
        for i in range(13):
            flwd = 2
            falf = 0.5
            omul = 0.25
            if i == 12:
                flwd = 6
                falf = 1
                omul = 1
            if plot_fcst and all_datasets[0].metadata['variable'] == "nino34":
                # plt.plot(np.arange(2, 8), january_forecasts[:, i], color='#23abd1', linewidth=flwd, alpha=falf)
                # plt.plot(np.arange(3, 9), february_forecasts[:, i], color='#23abd1', linewidth=flwd, alpha=falf)
                # plt.plot(np.arange(4, 10), march_forecasts[:, i], color='#23abd1', linewidth=flwd, alpha=falf)
                # plt.plot(np.arange(5, 11), april_forecasts[:, i], color='#23abd1', linewidth=flwd, alpha=falf)
                # plt.plot(np.arange(6, 12), may_forecasts[:, i], color='#23abd1', linewidth=flwd, alpha=falf)
                # plt.plot(np.arange(7, 13), june_forecasts[:, i], color='#23abd1', linewidth=flwd, alpha=falf)
                # plt.plot(np.arange(8, 14), july_forecasts[:, i], color='#23abd1', linewidth=flwd, alpha=falf)
                # plt.plot(np.arange(9, 15), august_forecasts[:, i], color='#23abd1', linewidth=flwd, alpha=falf)
                # plt.plot(np.arange(10, 16), september_forecasts[:, i], color='#23abd1', linewidth=flwd, alpha=falf)
                # plt.plot(np.arange(11, 17), october_forecasts[:, i], color='#23abd1', linewidth=flwd, alpha=falf)
                plt.plot(np.arange(12, 18), november_forecasts[:, i], color='#23abd1', linewidth=flwd, alpha=falf)
            if plot_fcst and all_datasets[0].metadata['variable'] == "nino12":
                plt.plot(np.arange(10, 16), onetwo_forecast[:, i], color='#23abd1', linewidth=flwd, alpha=falf)
            if plot_fcst and [0].metadata['variable'] == "nino3":
                plt.plot(np.arange(10, 16), three_forecast[:, i], color='#23abd1', linewidth=flwd, alpha=falf)
            if plot_fcst and [0].metadata['variable'] == "nino4":
                plt.plot(np.arange(10, 16), four_forecast[:, i], color='#23abd1', linewidth=flwd, alpha=falf)

        if plot_fcst: plt.text(14, 4.610, "Forecasts\n2026/27", color='#23abd1', fontsize=30, ha='left', va='center')
    plt.text(21, 2.5, f"Observed\n{first_year}-2025", color='lightgrey', fontsize=30, ha='center', va='center')

        # plt.fill_between([10, 11, 12], [3.5 - 0.6, 3.8 - 0.6, 3.9 - 1.0], [3.5 + 0.6, 3.8 + 0.6, 3.9 + 1.0],
        #                  color='royalblue', alpha=0.5, edgecolor=None)
        # plt.fill_between([10, 11, 12], [3.5 - 0.3, 3.8 - 0.3, 3.9 - 0.5], [3.5 + 0.3, 3.8 + 0.3, 3.9 + 0.5],
        #                  color='royalblue', alpha=0.5, edgecolor=None)
        # plt.plot([10, 11, 12], [3.5, 3.8, 3.9], color='royalblue', linewidth=4)

    plt.gca().set_xlabel('Month')
    if all_datasets[0].metadata['variable'] not in ["oni", "roni", "nino34", "nino3", "nino4", "nino12"]:
        plt.gca().set_ylabel(f"{FANCY_UNITS['degC']} difference from 1981-2010")

    if all_datasets[0].metadata['variable'] in ["oni", "roni"]:
        plt.gca().set_ylim(-2.5, 3.0)
    elif all_datasets[0].metadata['variable'] in ["nino12"]:
        plt.gca().set_ylim(-2.5, 7.1)
    elif all_datasets[0].metadata['variable'] in ["nino34", "nino3", "nino4"]:
        plt.gca().set_ylim(-2.5, 7.1)
    elif all_datasets[0].metadata['variable'] in ["sst"]:
        plt.gca().set_ylim(-0.2, 0.9)
    else:
        plt.gca().set_ylim(-1.5, 1.4)

    if all_datasets[0].metadata['variable'] in ["nino12", "nino3", "nino34", "nino4"]:
        plt.yticks([-2, -1, 0, 1, 2, 3, 4, 5, 6, 7], ["-2", "-1", "0", "1", "2", "3", "4", "5", "6", "°C 7"])
    elif all_datasets[0].metadata['variable'] in ["roni"]:
        plt.yticks([-2, -1, 0, 1, 2, 3], ["-2", "-1", "0", "1", "2", "3 °C"])
    else:
        plt.yticks([-2, -1, 0, 1, 2, 3, 4, 5], ["-2", "-1", "0", "1", "2", "3", "4", "°C 5"])

    plt.xticks(np.arange(1, 25, 1),
               [
                   'J', 'F', 'M', 'A', 'M', 'J', 'J', 'A', 'S', 'O', 'N', 'D',
                   'J', 'F', 'M', 'A', 'M', 'J', 'J', 'A', 'S', 'O', 'N', 'D'
               ]
               )

    if all_datasets[0].metadata['variable'] in ["roni"]:
        plt.title('The relative Niño 3.4 index was among the\nhighest on record in 2026',
                  fontdict={'font': 'Franklin Gothic Medium', 'fontsize': 40},
                  color="black",
                  y=1.16,
                  loc='left')
    else:
        plt.title('Sea-surface temperature anomalies in key El Niño region\nforecast to be warmest on record in 2026', fontsize=40,
                y=1.09,
                loc='left')
    if all_datasets[0].metadata['variable'] in ["nino12", "nino3", "nino34", "nino4"]:
        plt.text(0, 7.43, "Temperature difference from 1993-2009 average", fontsize=22, ha='left', color='dimgrey')
    elif all_datasets[0].metadata['variable'] in ["roni"]:
        plt.text(0, 3.43, "Temperature difference from 1991-2020 average", fontsize=22, ha='left', color='dimgrey')
    else:
        plt.text(0, 5.43, "Temperature difference from 1993-2009 average", fontsize=22, ha='left', color='dimgrey')

    import matplotlib.patheffects as PathEffects

    pew = PathEffects.withStroke(linewidth=1.5, foreground="w")
    peb = PathEffects.withStroke(linewidth=1.5, foreground="b")
    if all_datasets[0].metadata['variable'] not in ["oni", "roni", "sst", "nino34", "nino3", "nino4", "nino12"]:
        plt.gcf().text(0.52, 0.31, '1850-1969', color=colours[0], fontsize=30, ha='center', path_effects=[peb])
        plt.gcf().text(0.52, 0.40, '1970s', color=colours[1], fontsize=30, ha='center', path_effects=[peb])
        plt.gcf().text(0.52, 0.46, '1980s', color=colours[2], fontsize=30, ha='center', path_effects=[peb])
        plt.gcf().text(0.52, 0.50, '1990s', color=colours[3], fontsize=30, ha='center', path_effects=[peb])
        plt.gcf().text(0.52, 0.55, '2000s', color=colours[4], fontsize=30, ha='center', path_effects=[pew])
        plt.gcf().text(0.52, 0.59, '2010s', color=colours[5], fontsize=30, ha='center', path_effects=[pew])
        plt.gcf().text(0.52, 0.67, '2020s', color=colours[6], fontsize=30, ha='center', path_effects=[pew])

        plt.gcf().text(0.42, 0.78, '2026', color='darkred', fontsize=30, ha='center', path_effects=[pew])

    sources = [x.metadata['display_name'] for x in all_datasets]
    sources = ', '.join(sources)

    plt.gcf().text(.075, .012, f"Source: {sources} and GSCU", bbox={'facecolor': 'w', 'edgecolor': None}, fontsize=15)

    # plt.gcf().text(.90, .012, 'by @micefearboggis', ha='right', bbox={'facecolor': 'w', 'edgecolor': None})

    plt.savefig(out_dir / image_filename, bbox_inches='tight', pad_inches=0.2)
    plt.savefig(out_dir / image_filename.replace('.png', '.svg'), bbox_inches='tight', pad_inches=0.2)
    plt.close('all')

    return ''


def preindustrial_summary_plot(out_dir: Path, in_all_datasets: List[Union[TimeSeriesAnnual]],
                               image_filename: str, title: str) -> str:
    variables = get_list_of_unique_variables(in_all_datasets)

    plt.figure(figsize=[16, 9])

    for i, v in enumerate(variables):
        all_datasets = []
        for ds in in_all_datasets:
            if ds.metadata['variable'] == v:
                all_datasets.append(ds)

        holder = AveragesCollection(all_datasets)
        holder.expand = True
        holder.widest = True

        plt.fill_between([i, i + 1],
                         [holder.lower_range(), holder.lower_range()],
                         [holder.upper_range(), holder.upper_range()],
                         color='#7ea0f7'
                         )

        holder.widest = False

        plt.fill_between([i, i + 1],
                         [holder.lower_range(), holder.lower_range()],
                         [holder.upper_range(), holder.upper_range()],
                         color='#466dcf'
                         )

        holder.expand = False

        plt.fill_between([i, i + 1],
                         [holder.lower_range(), holder.lower_range()],
                         [holder.upper_range(), holder.upper_range()],
                         color='#173c99'
                         )

        plt.plot([i, i + 1], [holder.best_estimate(), holder.best_estimate()], color='black', linewidth=2)

        plt.text(i + 0.5, 0, equivalence(v), ha='center', va='center', fontsize=20)

    ylims = plt.gca().get_ylim()
    ylims = [ylims[0], ylims[1]]
    if ylims[1] < 0.1:
        ylims[1] = 0.1
    plt.gca().set_ylim(ylims[0], ylims[1])

    plt.savefig(out_dir / image_filename, bbox_inches=Bbox([[0.2, 0], [14.5, 9]]))
    plt.savefig(out_dir / image_filename.replace('png', 'pdf'))
    plt.savefig(out_dir / image_filename.replace('png', 'svg'))

    plt.close('all')

    caption = ''
    return caption


def interactive_widget(
        out_dir: Path,
        in_all_datasets: List[Union[TimeSeriesAnnual]],
        image_filename: str,
        title: str,
        id=None
):
    if id is None:
        raise RuntimeError("ID is None")

    cp_all_datasets = copy.deepcopy(in_all_datasets)

    chart = dw.get_chart(id)

    to_drop = ['uncertainty', 'climatology']
    for ds in cp_all_datasets:
        for v in to_drop:
            if v in ds.df.columns:
                ds.df = ds.df.drop(columns=[v])

    if len(cp_all_datasets) == 1:
        df = cp_all_datasets[0].df
    else:
        df = equalise_datasets(cp_all_datasets)

    to_drop = ['month', 'day']
    for v in to_drop:
        if v in df.columns:
            df = df.drop(columns=[v])

    if 'date' in df.columns:
        df['year'] = df['date']
        df = df.drop(columns=['date'])

    if 'time' in df.columns:
        df['year'] = df['time']
        df = df.drop(columns=['time'])

    if len(cp_all_datasets) == 1:
        df = df.rename(columns={'data': cp_all_datasets[0].metadata['display_name']})

    chart.data = df

    chart.update()
    chart.publish()

    iframe_code = chart.get_iframe_code(responsive=True)
    png_url = chart.get_png_url()

    caption = [iframe_code, png_url]

    return caption


def interactive_widget_uncertainty(
        out_dir: Path,
        in_all_datasets: List[Union[TimeSeriesAnnual]],
        image_filename: str,
        title: str,
        id=None
):
    if id is None:
        raise RuntimeError("ID is None")

    cp_all_datasets = copy.deepcopy(in_all_datasets)

    chart = dw.get_chart(id)

    to_drop = ['climatology']
    for ds in cp_all_datasets:
        for v in to_drop:
            if v in ds.df.columns:
                ds.df = ds.df.drop(columns=[v])

    # For each of the datasets add "display_name_lower" and "display_name_upper" ranges
    names_with_uncertainties = []
    for ds in cp_all_datasets:
        if "uncertainty" in ds.df.columns:
            display_name = ds.metadata['name']
            names_with_uncertainties.append(display_name)

    if len(cp_all_datasets) == 1:
        name = cp_all_datasets[0].metadata['name']
        df = cp_all_datasets[0].df
        df.rename(columns={'data': name}, inplace=True)
        df.rename(columns={'uncertainty': f"{name}_uncertainty"}, inplace=True)
    else:
        df = equalise_datasets(cp_all_datasets, uncertainty=True)

    for name in names_with_uncertainties:
        df[f'{name}_lower'] = df[name] - df[f"{name}_uncertainty"]
        df[f'{name}_upper'] = df[name] + df[f"{name}_uncertainty"]
        df = df.drop(columns=[f"{name}_uncertainty"])

    to_drop = ['month', 'day']
    for v in to_drop:
        if v in df.columns:
            df = df.drop(columns=[v])

    if 'date' in df.columns:
        df['year'] = df['date']
        df = df.drop(columns=['date'])

    if 'time' in df.columns:
        df['year'] = df['time']
        df = df.drop(columns=['time'])

    # if len(cp_all_datasets) == 1:
    #     df = df.rename(columns={'data': cp_all_datasets[0].metadata['display_name']})

    chart.data = df

    # Add shaded confidence interval area
    for name in names_with_uncertainties:
        chart.area_fills.append(
            dw.AreaFill(
                from_column=f"{name}_lower",
                to_column=f"{name}_upper",
                color="#cccccc",
                opacity=0.45,
            )
        )

    chart.update()
    chart = dw.get_chart(id)

    # And make the lines bounding the uncertainty range invisible
    for line in chart.lines:
        if "upper" in line.column or "lower" in line.column:
            line.width = dw.LineWidth.INVISIBLE

    chart.update()
    chart.publish()

    iframe_code = chart.get_iframe_code(responsive=True)
    png_url = chart.get_png_url()

    caption = [iframe_code, png_url]

    return caption
