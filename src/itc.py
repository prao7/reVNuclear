"""Generate Texas ITC energy community maps and GeoParquet files."""
import argparse
from pathlib import Path

import geopandas as gpd
from matplotlib import rc_context
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from shapely import coverage_union_all
from matplotlib.patches import Patch, Rectangle
import numpy as np
from rasterio.features import rasterize
from rasterio.transform import from_bounds

from .itc_eligibility import RULES, annual_eligibility

COLORS = {"Neither": "#e2e7eb", "Statistical area": "#2975a3",
          "Coal closure": "#ed922e", "Both": "#733f87"}
MAPS = {"eligibility_category": "Energy communities",
        "statistical_area_eligible": "Statistical areas",
        "coal_closure_eligible": "Coal closures", **RULES,
        "ffe_eligible": "Fossil fuel employment threshold"}


def tract_pixels(frame):
    """Rasterize tract IDs once for plotting. Exports retain full vector geometry."""
    bounds = frame.total_bounds
    width = 1500
    height = round(width * (bounds[3] - bounds[1]) / (bounds[2] - bounds[0]))
    return rasterize(zip(frame.geometry, range(1, len(frame) + 1)),
                     out_shape=(height, width), transform=from_bounds(*bounds, width, height),
                     dtype="uint16")


def publication_map(output, snapshots):
    """Render the four releases with vector boundaries at double-column width."""
    ink, muted = "#152e42", "#42596a"
    colors = ["#e1e6e9", "#307da4", "#eca13b", "#422655"]
    fig = Figure(figsize=(7.2, 9.3), facecolor="white")
    first = next(iter(snapshots.values()))
    state = coverage_union_all(first.geometry).simplify(60)
    left, bottom, right, top = state.bounds

    def label(x, y, message, size=8, color=ink, **kwargs):
        fig.text(x, y, message, fontsize=size, color=color, va="center", **kwargs)

    def rule(x, y, width):
        fig.add_artist(Line2D([x, x + width], [y, y], transform=fig.transFigure,
                              color="#b1c0cb", linewidth=.55))

    label(.04, .962, "Energy community eligibility in Texas, 2023–2026",
          15, weight="bold")
    label(.04, .93, f"Annual designations across {len(first):,} census tracts. "
          "Percentages show the share of tracts meeting either criterion.", 8, muted)
    for i, (year, frame) in enumerate(snapshots.items()):
        x, y = .04 + .48 * (i % 2), .902 - .337 * (i // 2)
        rule(x, y, .44)
        count = frame.energy_community_eligible.sum()
        label(x, y - .021, f"({chr(97 + i)})  {year}", 10, weight="bold")
        label(x + .44, y - .021, f"{count:,} tracts  ({count / len(frame):.1%})",
              8.5, muted, ha="right")
        ax = fig.add_axes([x, y - .319, .44, .279])
        ax.set_axis_off()
        ax.set_aspect("equal")
        ax.set_xlim(left - 5000, right + 5000)
        ax.set_ylim(bottom - 5000, top + 5000)
        # Dissolve shared tract edges before simplifying for print only.
        gpd.GeoSeries([state]).plot(ax=ax, color=colors[0])
        for category, color in zip(list(COLORS)[1:], colors[1:]):
            region = coverage_union_all(frame.geometry[frame.eligibility_category == category])
            if not region.is_empty:
                gpd.GeoSeries([region.simplify(60)]).plot(ax=ax, color=color)
        gpd.GeoSeries([state]).boundary.plot(ax=ax, color=muted, linewidth=.35)
        if i == 0:
            sx, sy = left + 20000, bottom + 45000
            ax.plot([sx, sx + 200000], [sy, sy], color=ink, lw=.9,
                    marker="|", markersize=4)
            ax.text(sx + 100000, sy + 26000, "200 km", ha="center", fontsize=7, color=ink)

    label(.04, .216, "Potential credits for qualifying projects", 9.5, weight="bold")
    for i, (category, color) in enumerate(zip(COLORS, colors)):
        x = .04 + .234 * i
        fig.add_artist(Rectangle((x, .191), .218, .009, transform=fig.transFigure,
                                 facecolor=color))
        label(x, .175, category + (" only" if i in (1, 2) else ""), 8, weight="bold")
        label(x, .155, "ITC   8% or 40%" if i else "ITC   6% or 30%", 8)
        label(x, .137, "PTC  +10% of credit" if i else "PTC  No mapped bonus", 7.5)
    rule(.04, .118, .92)
    notes = [
        "Rates illustrate current law across historical maps. The investment tax credit (ITC) shows base and enhanced",
        "rates. The higher rate requires prevailing wage and apprenticeship compliance or an exception. The production",
        "tax credit (PTC) is an alternative. Overlap earns one bonus. Brownfields and other bonuses are excluded.",
    ]
    for i, line in enumerate(notes):
        label(.04, .101 - .015 * i, line, 7, muted)
    label(.04, .044, "Sources   DOE NETL (2023–24) · IRS Notices 2025-31 and 2026-39 · 26 USC §§ 45Y and 48E", 7)
    label(.04, .028, "Boundaries   U.S. Census Bureau TIGER/Line 2020 · CONUS Albers equal-area projection (EPSG 5070)", 7)
    with rc_context({"pdf.fonttype": 42, "path.simplify": False}):
        fig.savefig(output / "eligibility_category.pdf")
        fig.savefig(output / "eligibility_category.png", dpi=600)
    fig.clear()


def plot_comparison(output, key, title, snapshots, pixels):
    palette = {False: COLORS["Neither"], True: COLORS["Statistical area"]}
    fig = Figure(figsize=(10, 9), facecolor="white")
    axes = fig.subplots(2, 2)
    fig.subplots_adjust(top=.88, bottom=.085, left=.035, right=.965,
                        wspace=.04, hspace=.17)
    fig.suptitle(f"Texas  |  {title}", fontsize=20, weight="bold", y=.98)
    fig.text(.5, .925, "Annual releases   /   2020 census tracts   /   NETL & IRS",
             ha="center", color="#495969")
    from matplotlib.colors import to_rgba
    for ax, (year, frame) in zip(axes.flat, snapshots.items()):
        ax.set_axis_off()
        values = frame[key]
        if values.isna().all():
            ax.set_title(str(year))
            ax.text(.5, .5, "Standalone employment data unavailable", ha="center")
            continue
        colors = np.array([to_rgba("white")] + [to_rgba(palette[v]) for v in values])
        ax.imshow(colors[pixels], interpolation="nearest")
        selected = values
        if key in ("statistical_area_eligible", "ffe_eligible"):
            label = f"{frame.loc[selected, 'county_geoid'].nunique()} counties"
        else:
            label = f"{selected.sum():,} tracts"
        ax.set_title(f"{year}    /    {label}", fontsize=13)
    fig.legend([Patch(color=c) for c in palette.values()], ["No", "Yes"],
                   loc="lower center", ncol=2, frameon=False, borderaxespad=1.4)
    fig.savefig(output / f"{key}.png", dpi=180)
    fig.clear()


def generate(input_dir, output):
    output.mkdir(parents=True, exist_ok=True)
    snapshots = {}
    for year, frame in annual_eligibility(input_dir):
        frame.to_parquet(output / f"tx_{year}.parquet", index=False)
        snapshots[year] = frame
        if len(snapshots) == 1:
            pixels = tract_pixels(frame)
        print(f"{year}  {frame.energy_community_eligible.sum():,} eligible Texas tracts")
    for key, title in MAPS.items():
        if key == "eligibility_category":
            publication_map(output, snapshots)
        else:
            plot_comparison(output, key, title, snapshots, pixels)
    print(f"Saved annual GeoParquet files and comparison maps in {output}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path, help="Folder containing 2023–2026 ITC data")
    parser.add_argument("--output", type=Path, default=Path("outputs/itc"))
    args = parser.parse_args()
    try:
        generate(args.input, args.output)
    except (OSError, ValueError, KeyError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
