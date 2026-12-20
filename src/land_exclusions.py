"""Map Texas reactor siting classes from the supply availability GeoTIFF."""
import argparse
import csv
from pathlib import Path

import numpy as np
from matplotlib import rc_context
from matplotlib.colors import to_rgb
from matplotlib.figure import Figure
from matplotlib.patches import Rectangle
from rasterio.plot import plotting_extent
from rasterio.warp import reproject, Resampling

from .land_exclusions_data_layer import read_supply_classes

INK = "#152e42"
MUTED = "#465e70"
CONSTRAINED = "#c2c7cc"
UNKNOWN = "#b23265"


def read_legend(path):
    colors, labels = {}, {}
    with path.open(encoding="utf-8-sig") as stream:
        for row in csv.reader(stream):
            if not row or not row[0].isdigit():
                continue
            code = int(row[0])
            labels[code] = row[5]
            colors[code] = tuple(int(c) / 255 for c in row[1:4])
    if not set(range(1, 10)).issubset(labels):
        raise ValueError("Expected the nine Texas reactor classes in colormap_fig2.txt")
    return labels, colors


def generate(path, output):
    labels, colors = read_legend(path.with_name("colormap_fig2.txt"))
    grid, transform, crs = read_supply_classes(path)
    codes, frequencies = np.unique(grid.compressed(), return_counts=True)
    counts = dict(zip(codes.tolist(), frequencies.tolist()))
    total = sum(counts.values())
    if not total:
        raise ValueError("No valid cells in the supply raster")
    unknown = sorted(set(counts) - labels.keys())
    output.mkdir(parents=True, exist_ok=True)
    with (output / "supply_availability.csv").open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["code", "class", "cell_count", "percent_of_valid_cells"])
        for k, n in counts.items():
            writer.writerow([k, labels.get(k, "Unclassified"), n, f"{100*n/total:.6f}"])

    render_map(path, output / "supply_availability", grid, transform, crs, labels,
               colors, counts, "Nuclear siting availability in Texas")
    print(f"Saved map and cell counts to {output}. Unclassified codes: {unknown}")


def render_map(path, destination, grid, transform, crs, labels, colors, counts, title):
    total = sum(counts.values())
    constrained = {k for k in labels if "constraint" in labels[k]}
    unknown = sorted(set(counts) - labels.keys())
    # Project only the display grid. All statistics use the original pixels.
    projected, affine = reproject(
        grid.filled(), src_transform=transform, src_crs=crs, src_nodata=grid.fill_value,
        dst_crs="EPSG:5070", dst_nodata=grid.fill_value, dst_resolution=400,
        resampling=Resampling.nearest)
    pixels = projected.squeeze()
    rgb = np.full((*pixels.shape, 3), 255, dtype=np.uint8)
    for k in counts:
        color = CONSTRAINED if k in constrained else colors.get(k, UNKNOWN)
        rgb[pixels == k] = np.rint(np.array(to_rgb(color)) * 255)

    fig = Figure(figsize=(7.2, 9.3), facecolor="white")

    def text(x, y, message, size=8, bold=False, color=INK, **kwargs):
        fig.text(x, y, message, fontsize=size, weight="bold" if bold else "normal",
                 va="center", color=color, **kwargs)

    def swatch(x, y, color):
        fig.add_artist(Rectangle((x, y - .007), .025, .014, transform=fig.transFigure,
                                 facecolor=color, edgecolor="#88999c", linewidth=.25))

    text(.045, .955, title, 16, True)
    available = sum(counts.get(k, 0) for k in range(1, 10))
    text(.045, .921, f"{available:,} of {total:,} mapped cells ({available/total:.1%}) "
         "have a reactor-size classification.", 9, color=MUTED)
    ax = fig.add_axes([.04, .276, .92, .627])
    ax.set_axis_off()
    ax.imshow(rgb, extent=plotting_extent(pixels, affine), interpolation="nearest")
    left, right, bottom, top = ax.axis()
    sx, sy = left + .06 * (right - left), bottom + .08 * (top - bottom)
    ax.plot([sx, sx + 200000], [sy, sy], color=INK, lw=.9, marker="|", markersize=4)
    ax.text(sx + 100000, sy + 22000, "200 km", ha="center", fontsize=7, color=INK)

    for x, name, group in [(.045, "MMR", range(1, 4)), (.36, "SMR", range(4, 8)),
                           (.675, "LWR", range(8, 10))]:
        text(x, .257, name, 9, True)
        for i, k in enumerate(group):
            y = .231 - .023 * i
            swatch(x, y, colors[k])
            capacity = labels[k].split()[1].removesuffix("MWe")
            text(x + .037, y, f"{int(capacity):,} MWe")
            text(x + .265, y, f"{counts.get(k,0)/total:.1%}", color=MUTED, ha="right")

    swatch(.045, .128, CONSTRAINED)
    excluded = sum(counts.get(k, 0) for k in constrained)
    text(.082, .128, f"One or more constraints ({excluded/total:.1%})")
    if unknown:
        swatch(.565, .128, UNKNOWN)
        text(.602, .128, f"Unclassified ({sum(counts[k] for k in unknown):,} cells)")
    text(.045, .092, "Percentages count original grid cells. White areas have no data. "
         "Each color indicates a siting class.", 7.5, color=MUTED)
    text(.045, .073, "Reactor ratings describe individual units. Summing them across cells "
         "would overstate buildable capacity.", 7.5, color=MUTED)
    text(.045, .046, "Source   L’Her et al. (2024), Nature Energy 9, 725–734  ·  "
         "doi:10.1038/s41560-024-01512-y", 7)
    text(.045, .029, f"Inputs   {path.name}  ·  colormap_fig2.txt     /     "
         "CONUS Albers equal-area projection (EPSG 5070)", 7)
    with rc_context({"pdf.fonttype": 42}):
        for extension in ("pdf", "png"):
            fig.savefig(destination.with_suffix(f".{extension}"), dpi=600)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path, help="Texas GeoTIFF or tx_data folder")
    parser.add_argument("--output", type=Path, default=Path("outputs/land_exclusions"))
    args = parser.parse_args()
    path = args.input / "texas.tif" if args.input.is_dir() else args.input
    try:
        generate(path, args.output)
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
