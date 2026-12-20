"""Stage 1 technical supply by maximum reactor size, before project selection."""
import geopandas as gpd
import numpy as np
import pandas as pd
from matplotlib import rc_context
from matplotlib.figure import Figure
from matplotlib.ticker import StrMethodFormatter, NullLocator

from .land_exclusions import INK, MUTED, read_legend, render_map
from .land_exclusions_data_layer import read_supply_classes


def candidate_cells(grid, transform, crs, labels):
    """Keep each classified pixel once, with a stable zero-based source ID."""
    rows, cols = np.nonzero(np.isin(grid.filled(0), range(1, 10)))
    if not len(rows):
        raise ValueError("No reactor-classified cells in input")
    codes = grid.data[rows, cols]
    x, y = transform * (cols + .5, rows + .5)
    cells = gpd.GeoDataFrame({
        "cell_id": rows * grid.shape[1] + cols,
        "row": rows, "col": cols, "raster_class": codes,
    }, geometry=gpd.points_from_xy(x, y), crs=crs)
    classes = {}
    for code in range(1, 10):
        technology, size = labels[code].split()
        classes[code] = technology, int(size.removesuffix("MWe"))
    cells["technology"] = cells.raster_class.map({k: v[0] for k, v in classes.items()})
    cells["max_unit_mwe"] = cells.raster_class.map({k: v[1] for k, v in classes.items()})
    return cells


def technical_curve(cells):
    groups = ["raster_class", "technology", "max_unit_mwe"]
    curve = cells.groupby(groups).size().reset_index(name="candidate_cells")
    curve = curve.sort_values("max_unit_mwe", ascending=False).reset_index(drop=True)
    curve["cumulative_cells"] = curve.candidate_cells.cumsum()
    curve["cumulative_percent"] = 100 * curve.cumulative_cells / len(cells)
    return curve


def plot_curve(curve, output):
    fig = Figure(figsize=(7.2, 4.8), facecolor="white")
    fig.text(.055, .92, "Texas nuclear siting potential by reactor size",
             fontsize=14, weight="bold", color=INK)
    fig.text(.055, .865, "Stage 1    /    Each cell enters once at its largest mapped unit rating.",
             fontsize=9, color=MUTED)
    ax = fig.add_axes([.14, .245, .81, .55])
    sizes = curve.max_unit_mwe.to_numpy()
    edges = np.r_[0, curve.cumulative_cells.to_numpy()]
    ax.set_yscale("log")
    ax.stairs(sizes, edges, baseline=None, color="#00695c", linewidth=1.8)
    ax.scatter(edges[1:], sizes, color="#00695c", s=14, zorder=3, clip_on=False)
    ax.set_yticks(sizes, [f"{v:,}" for v in sizes])
    ax.yaxis.set_minor_locator(NullLocator())
    ax.set_xlim(0, edges[-1])
    ax.xaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
    ax.set_xlabel("Cumulative candidate cells, largest class first", fontsize=9, labelpad=7)
    ax.set_ylabel("Maximum unit rating (MWe, log scale)", fontsize=9)
    ax.tick_params(labelsize=8, colors=INK, length=0, pad=5)
    ax.spines[:].set_visible(False)
    ax.set_axisbelow(True)
    ax.grid(color="#dde4e8", lw=.55)
    fig.text(.055, .085, "Adjacent cells may describe the same potential site. Project spacing, "
             "grid access and costs are excluded.", fontsize=7.5, color=MUTED)
    fig.text(.055, .04, "Source   L’Her et al. (2024), Nature Energy 9, 725–734  ·  "
             "doi:10.1038/s41560-024-01512-y", fontsize=7, color=INK)
    with rc_context({"pdf.fonttype": 42}):
        for ext in ("png", "pdf"):
            fig.savefig(output / f"supply_curve.{ext}", dpi=600)


def generate(path, output):
    labels, colors = read_legend(path.with_name("colormap_fig2.txt"))
    grid, transform, crs = read_supply_classes(path)
    cells = candidate_cells(grid, transform, crs, labels)
    curve = technical_curve(cells)
    output.mkdir(parents=True, exist_ok=True)
    cells.to_parquet(output / "candidate_cells.parquet", index=False)
    curve.to_csv(output / "supply_curve.csv", index=False, float_format="%.6f")
    plot_curve(curve, output)
    counts = dict(zip(*np.unique(grid.compressed(), return_counts=True)))
    render_map(path, output / "siting_map", grid, transform, crs, labels, colors, counts,
               "Stage 1   |   Maximum reactor size by Texas grid cell")
    print(f"Stage 1: {len(cells):,} candidate cells across {len(curve)} classes in {output}")
