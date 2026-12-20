"""Map a TAMU PowerSystems JSON independently of the ITC analysis."""
import argparse
import json
from pathlib import Path

import geopandas as gpd
from matplotlib import rc_context
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from shapely import LineString, coverage_union_all

from .geography import texas_boundary

STYLES = {115: ("#718897", .45), 161: ("#008574", .65),
          230: ("#cc581c", 1.0), 500: ("#532a78", 1.45)}


def transmission_lines(path):
    """Resolve Line -> Arc -> Bus references and retain parallel circuits."""
    data = json.loads(Path(path).read_text())
    if "data" not in data:
        raise ValueError("Select a system JSON instead of a validation descriptor.")
    components = data["data"]["components"]
    index = {c["internal"]["uuid"]["value"]: c for c in components}
    records = []
    for line in components:
        if line["__metadata__"]["type"] != "Line":
            continue
        arc = index[line["arc"]["value"]]
        start, end = [index[arc[key]["value"]] for key in ("from", "to")]
        voltage = start["base_voltage"]
        if voltage != end["base_voltage"] or voltage not in STYLES:
            raise ValueError(f"Unexpected endpoint voltages for {line['name']}")
        points = [(bus["ext"]["x"], bus["ext"]["y"]) for bus in (start, end)]
        if points[0] == points[1]:
            raise ValueError(f"Coincident endpoints for {line['name']}")
        records.append(dict(line_id=line["internal"]["uuid"]["value"], name=line["name"],
                            from_bus=start["number"], to_bus=end["number"],
                            from_name=start["name"], to_name=end["name"],
                            voltage_kv=int(voltage), available=line["available"],
                            rate_system_base=float(line["rate"]), geometry=LineString(points)))
    if not records:
        raise ValueError("No Line records found")
    lines = gpd.GeoDataFrame(records, crs=4326).to_crs(5070)
    lines["bus_pair"] = [f"{min(a,b)}-{max(a,b)}" for a,b in zip(lines.from_bus, lines.to_bus)]
    lines["circuits"] = lines.groupby("bus_pair").line_id.transform("size")
    return lines


def render(lines, boundary, output, system):
    state = coverage_union_all(gpd.read_file(boundary, columns=[]).to_crs(5070).geometry)
    state = gpd.GeoSeries([state.simplify(60)], crs=5070)
    fig = Figure(figsize=(7.2, 8.4), facecolor="white")
    ink = "#152e42"
    fig.text(.045, .95, "Texas transmission network", fontsize=17, weight="bold", color=ink)
    fig.text(.045, .919, f"TAMU ERCOT model   /   {len(lines):,} circuits   /   "
             f"{lines.bus_pair.nunique():,} bus pairs", fontsize=10, color=ink)
    ax = fig.add_axes([.035, .154, .93, .742])
    ax.set_axis_off()
    state.plot(ax=ax, color="#f3f5f6", edgecolor="#8598a5", linewidth=.5)
    ax.margins(.01)
    handles = []
    for kv, (color, width) in STYLES.items():
        group = lines[lines.voltage_kv == kv]
        if group.empty:
            continue
        group.drop_duplicates("bus_pair").plot(ax=ax, color=color, linewidth=width)
        handles.append(Line2D([], [], color=color, lw=width * 2,
                              label=f"{kv} kV  ({len(group):,})"))
    fig.legend(handles=handles, loc="center", bbox_to_anchor=(.5, .126),
               ncol=len(handles), frameon=False, fontsize=8.5)
    fig.text(.045, .082, "Straight segments connect modeled buses. Parallel circuits share a segment. "
             "Counts refer to circuits.", fontsize=7, color=ink)
    fig.text(.045, .055, f"System   {system.name}    /    PowerSystems Line records only",
             fontsize=7, color=ink)
    fig.text(.045, .033, "Boundary   U.S. Census Bureau TIGER/Line 2020    /    CONUS Albers (EPSG 5070)",
             fontsize=7, color=ink)
    with rc_context({"pdf.fonttype": 42}):
        fig.savefig(output / "transmission.pdf")
        fig.savefig(output / "transmission.png", dpi=600)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path, help="TAMU system JSON")
    parser.add_argument("--output", type=Path, default=Path("outputs/transmission"))
    args = parser.parse_args()
    try:
        lines = transmission_lines(args.input)
        boundary = texas_boundary(args.input.parent.parent)
        output = args.output / args.input.stem
        output.mkdir(parents=True, exist_ok=True)
        render(lines, boundary, output, args.input)
        lines.to_parquet(output / "lines.parquet", index=False)
        print(f"Saved {len(lines):,} circuits and transmission maps in {output}")
    except (ValueError, KeyError, OSError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
