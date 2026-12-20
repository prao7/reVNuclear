"""Stage 2 screening costs for connecting the largest unit at each Texas cell."""
import numpy as np
import pandas as pd
from matplotlib import colormaps, rc_context
from matplotlib.cm import ScalarMappable
from matplotlib.colors import ListedColormap, BoundaryNorm, LogNorm
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from rasterio.plot import plotting_extent
from rasterio.warp import reproject, Resampling
from scipy.spatial import cKDTree

from .atb import FOLDER
from .land_exclusions import INK, MUTED, read_legend
from .land_exclusions_data_layer import read_supply_classes
from .supply_curve import candidate_cells
from .transmission import transmission_lines

REGION = "southeast_ercot"
METERS_PER_MILE = 1609.344


POLICY = pd.read_csv(FOLDER / "federal_policy_reference.csv").iloc[0]


def cost_inputs(folder, region=REGION):
    def read(name, key="voltage_kv"):
        return pd.read_csv(folder / name).set_index(key, verify_integrity=True)

    fixed = read("table9_substation_2019_usd.csv")[region]
    line = read("table5_line_2019_usd_per_mile.csv")[region]
    rates = pd.DataFrame({"substation_usd": fixed, "usd_per_mile": line}).sort_index()
    scenario = read("reactor_spur_scenario.csv", "max_unit_mwe").spur_kv
    if not (rates > 0).all().all() or not scenario.isin(rates.index).all():
        raise ValueError("Every scenario voltage must have positive line and substation costs")
    return rates * (POLICY.cpi_2023 / POLICY.cpi_2019), scenario


def price_connections(cells, lines, rates, scenario, routing_factor=1):
    """Use active line endpoints as candidate POIs, with no inferred bus headroom."""
    cells = cells.to_crs(5070)
    # For an intermediate fleet rating, use the next configured size class.
    capacity = cells.get("capacity_mwe", cells.max_unit_mwe)
    cells["spur_kv"] = scenario.sort_index().reindex(capacity, method="bfill").to_numpy()
    if cells.spur_kv.isna().any():
        raise ValueError("Missing reactor size in reactor_spur_scenario.csv")
    buses = {}
    for line in lines[lines.available].itertuples():
        for bus, xy in zip((line.from_bus, line.to_bus), line.geometry.coords):
            buses[bus] = (line.voltage_kv, *xy)
    ids = np.array(sorted(buses), dtype=int)
    coords = np.array([buses[b] for b in ids], dtype=float).reshape(-1, 3)
    points = np.column_stack([cells.geometry.x, cells.geometry.y])
    selected = np.empty(len(cells), dtype=int)
    miles = np.empty(len(cells))
    for kv, ix in cells.groupby("spur_kv").indices.items():
        eligible = np.flatnonzero(coords[:, 0] >= kv)
        if eligible.size == 0:
            raise ValueError(f"No active line endpoints at or above {kv} kV")
        distance, nearest = cKDTree(coords[eligible, 1:]).query(points[ix])
        selected[ix] = eligible[nearest]
        miles[ix] = distance / METERS_PER_MILE
    cells["bus_id"] = ids[selected]
    cells["bus_kv"] = coords[selected, 0].astype(int)
    cells["distance_miles"] = miles
    cells["substation_usd"] = cells.spur_kv.map(rates.substation_usd)
    cells["dollar_year"] = 2023
    cells["spur_usd"] = routing_factor * miles * cells.spur_kv.map(rates.usd_per_mile)
    cells["connection_usd"] = cells.substation_usd + cells.spur_usd
    cells["usd_per_kw"] = cells.connection_usd / (1000 * capacity)
    return cells


def display_grid(cells, grid, transform, crs, resolution=400):
    # Project row indices once so rendering never interpolates across reactor classes.
    index = np.where(np.ma.getmaskarray(grid), -1, 0).astype("int32")
    index[cells.row, cells.col] = np.arange(1, len(cells) + 1)
    projected, affine = reproject(index, src_transform=transform, src_crs=crs,
                                  src_nodata=-1, dst_nodata=-1, dst_resolution=resolution,
                                  dst_crs="EPSG:5070", resampling=Resampling.nearest)
    pixels = projected.squeeze()
    extent = plotting_extent(pixels, affine)
    return pixels, extent


def plot_costs(output, cells, lines, grid, transform, crs, rates):
    pixels, extent = display_grid(cells, grid, transform, crs)
    segments = lines.drop_duplicates("bus_pair")
    for fixed in (True, False):
        fig = Figure(figsize=(7.2, 9), facecolor="white")
        ax = fig.add_axes([.035, .238, .93, .645])
        ax.set_axis_off()
        if fixed:
            name = "substation_cost"
            title = "Texas nuclear sites and substation upgrade costs"
            subtitle = "Fixed cost per candidate by assumed spur voltage   /   2023 USD"
            cmap = ListedColormap(["#fae5aa", "#eead59", "#cd603f", "#862451"])
            norm = BoundaryNorm(np.arange(len(rates) + 1) - .5, cmap.N)
            values = rates.index.get_indexer(cells.spur_kv)
        else:
            name = "interconnection_cost"
            title = "Estimated grid connection cost for Texas nuclear sites"
            subtitle = "Spur construction and substation upgrade per kW of maximum unit rating   /   2023 USD"
            cmap = colormaps["YlOrRd"].copy()
            norm = LogNorm(vmin=10, vmax=10000, clip=True)
            values = cells.usd_per_kw
        fig.text(.045, .95, title, size=13, weight="bold", color=INK)
        fig.text(.045, .916, subtitle, size=8.5, color=MUTED)
        layer = np.r_[np.nan, values][pixels.clip(min=0)]
        rgba = cmap(norm(layer), bytes=True)
        rgba[pixels == 0] = [220, 225, 229, 255]
        rgba[pixels < 0] = 255
        ax.imshow(rgba, extent=extent, interpolation="nearest")
        widths = {115: .28, 161: .44, 230: .68, 500: 1.05}
        for kv, width in widths.items():
            subset = segments[segments.voltage_kv == kv]
            if not subset.empty:
                subset.plot(ax=ax, color="#103455", linewidth=width, alpha=.88)
        ax.set_xlim(extent[:2])
        ax.set_ylim(extent[2:])
        handles = [Line2D([], [], color="#103455", lw=w, label=f"{v} kV")
                   for v, w in widths.items()]
        handles.append(Patch(color="#dce1e5", label="No candidate"))
        fig.legend(handles=handles, loc="center", bbox_to_anchor=(.5, .212),
                   ncol=5, frameon=False, fontsize=7.5)
        if fixed:
            patches = [Patch(color=cmap(i), label=f"{v} kV   ${cost/1e6:.3f}M")
                       for i, (v, cost) in enumerate(rates.substation_usd.items())]
            fig.legend(handles=patches, loc="center", bbox_to_anchor=(.5, .157),
                                ncol=4, frameon=False, fontsize=8)
        else:
            bar = fig.colorbar(ScalarMappable(norm=norm, cmap=cmap),
                               cax=fig.add_axes([.12, .159, .76, .013]),
                               orientation="horizontal", extend="both")
            bar.set_ticks([10, 100, 1000, 10000], labels=["$10", "$100", "$1,000", "$10,000 / kW"])
            bar.ax.tick_params(labelsize=7, length=2)
            bar.outline.set_visible(False)
        fig.text(.045, .096, "Blue lines connect TAMU ERCOT bus coordinates. Line width indicates network voltage.",
                 size=7.5, color=INK)
        fig.text(.045, .073, "Screening scenario only. The 500 kV proxy covers units above 400 MW. Grid capacity is untested.",
                 size=7.3, color=MUTED)
        fig.text(.045, .049, "Costs   Lopez et al. (2024), NREL/TP-6A20-87843, Tables 5 and 9   ·   Southeast proxy for ERCOT",
                 size=7, color=MUTED)
        fig.text(.045, .028, "Siting   L’Her et al. (2024), Nature Energy 9, 725–734   ·   CONUS Albers (EPSG 5070)",
                 size=7, color=MUTED)
        with rc_context({"pdf.fonttype": 42}):
            for ext in ("pdf", "png"):
                fig.savefig(output / f"{name}.{ext}", dpi=600)
        fig.clear()


def generate_interconnection(path, system, costs, output):
    rates, scenario = cost_inputs(costs)
    lines = transmission_lines(system)
    grid, transform, crs = read_supply_classes(path)
    labels, _ = read_legend(path.with_name("colormap_fig2.txt"))
    cells = candidate_cells(grid, transform, crs, labels)
    priced = price_connections(cells, lines, rates, scenario)
    output.mkdir(parents=True, exist_ok=True)
    priced.to_parquet(output / "connections.parquet", index=False)
    summary = priced.groupby(["technology", "max_unit_mwe", "spur_kv"]).agg(
        cells=("cell_id", "size"), median_miles=("distance_miles", "median"),
        substation_usd=("substation_usd", "first"), median_spur_usd=("spur_usd", "median"),
        median_usd_per_kw=("usd_per_kw", "median"))
    summary["dollar_year"] = 2023
    summary.sort_index(level="max_unit_mwe").to_csv(output / "cost_summary.csv", float_format="%.3f")
    plot_costs(output, priced, lines, grid, transform, crs, rates)
    print(f"Stage 2: priced {len(priced):,} candidate connections in {output}")
