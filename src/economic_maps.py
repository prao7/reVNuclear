"""One spatial supply map for each ATB case and policy year."""
import numpy as np
import rasterio
from matplotlib import colormaps, rc_context
from matplotlib.cm import ScalarMappable
from matplotlib.collections import LineCollection
from matplotlib.colors import LogNorm, to_rgba
from matplotlib.figure import Figure
from matplotlib.patches import Patch
from matplotlib.ticker import NullLocator

from .land_exclusions import INK, MUTED

EC = {"Neither": "#d8e8ec", "Statistical area": "#3586ae", "Coal closure": "#efa332", "Both": "#46255e"}


def render(args, lines, pixels, extent, rgba, title, subtitle, path, scale=None):
    fig = Figure(figsize=(7.2, 8.5))
    fig.text(.05, .946, title, size=15, weight="bold", color=INK)
    fig.text(.05, .91, subtitle, size=8.5, color=MUTED)
    ax = fig.add_axes([.03, .205, .94, .68])
    image = rgba[np.maximum(pixels - 1, 0)]
    image[pixels < 0] = 255
    image[pixels == 0] = [222, 225, 228, 255]
    ax.imshow(image, extent=extent, interpolation="nearest")
    if args.transmission_overlay == "true":
        segments = [np.asarray(line.coords) for line in lines.drop_duplicates("bus_pair").geometry]
        ax.add_collection(LineCollection(segments, colors="#122439", linewidths=.32, alpha=.66))
    ax.set_xlim(extent[:2])
    ax.set_ylim(extent[2:])
    ax.set_axis_off()
    if scale is None:
        fig.legend(handles=[Patch(color=c, label=k) for k,c in EC.items()],
                   loc="center", bbox_to_anchor=(.5, .158), ncol=4, frameon=False, fontsize=8)
    else:
        bar = fig.colorbar(scale, orientation="horizontal", extend="both",
                           cax=fig.add_axes([.14, .17, .72, .016]))
        bar.set_ticks([20, 50, 100, 200, 500, 1000], labels=["20", "50", "100", "200", "500", "1,000"])
        bar.ax.xaxis.set_minor_locator(NullLocator())
        bar.ax.tick_params(labelsize=8)
        bar.set_label("Net levelized cost of electricity (2023 USD/MWh)", fontsize=8)
    note = "Gray indicates no selected candidate."
    if args.transmission_overlay == "true":
        note += " Lines connect modeled TAMU ERCOT buses."
    fig.text(.05, .077, note, size=7.5, color=MUTED)
    fig.text(.05, .053, "Statewide Texas proxy  /  Maximum mapped reactor rating per cell  /  CONUS Albers",
             size=7.5, color=MUTED)
    fig.text(.05, .026, "L’Her et al. (2024)  ·  Lopez et al. (2024)  ·  NETL / IRS  ·  NLR Electricity ATB 2025",
             size=7, color=MUTED)
    formats = ("pdf", "png") if args.figure_format == "both" else [args.figure_format.lower()]
    with rc_context({"pdf.fonttype": 42}):
        for ext in formats:
            fig.savefig(path.with_suffix("." + ext), dpi=300)
    fig.clear()


def draw_eligibility(args, frame, lines, pixels, extent, year):
    rgba = np.tile(np.array([205, 52, 122, 255], dtype="uint8"), (len(frame), 1))
    for label, color in EC.items():
        rgba[frame.eligibility_category.eq(label)] = np.rint(np.array(to_rgba(color))*255)
    render(args, lines, pixels, extent, rgba, f"Texas energy communities, {year}",
           "Magenta indicates an unresolved census tract.", args.output / f"eligibility_{year}")


def draw_site(args, frame, lines, grid, transform, crs, pixels, extent, case, year, path):
    # Native raster preserves exact cell alignment. Only the printed map is projected.
    capacity = np.where(np.ma.getmaskarray(grid), np.nan, 0).astype("float32")
    costs = np.full(grid.shape, np.nan, dtype="float32")
    capacity[frame.row, frame.col] = frame.capacity_mwe
    costs[frame.row, frame.col] = frame.optimal_lcoe
    with rasterio.open(path.with_suffix(".tif"), "w", driver="GTiff", width=grid.shape[1],
                       height=grid.shape[0], count=2, dtype="float32", crs=crs, transform=transform,
                       nodata=np.nan, compress="deflate") as dst:
        dst.write(capacity, 1)
        dst.write(costs, 2)
        dst.set_band_description(1, "Selected capacity (MWe)")
        dst.set_band_description(2, "Net LCOE (2023 USD/MWh)")
        dst.update_tags(atb_case=case, projection_year=args.projection_year, eligibility_year=year,
                        recovery_years=args.recovery_years, grid_cost_source=args.grid_cost_source)
    scale = ScalarMappable(norm=LogNorm(20, 1000, clip=True), cmap=colormaps["viridis_r"])
    render(args, lines, pixels, extent, scale.to_rgba(frame.optimal_lcoe, bytes=True),
           f"Texas nuclear supply  /  {year} eligibility",
           f"ATB {args.projection_year} {case}   ·   {args.recovery_years}-year recovery   ·   "
           f"Grid cost: {args.grid_cost_source}   ·   Lowest cost across credit options",
           path, scale)
