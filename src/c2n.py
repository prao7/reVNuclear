"""Locate retired coal generators and compare nuclear reuse options."""
import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from matplotlib.figure import Figure

from .atb import benchmarks
from .economics import apply_reuse, reuse_case
from .interconnection import cost_inputs, price_connections
from .itc_eligibility import annual_eligibility
from .land_exclusions import read_legend
from .transmission import transmission_lines


def inventory(path):
    data = pd.read_parquet("input_data/eia860/retired_coal.parquet")
    retired = data[data.state.eq("TX") & data.status.eq("RE")]
    sites = retired.groupby("plant_id").agg(
        plant_name=("plant_name", "last"), county=("county", "last"), ba=("ba", "last"),
        latitude=("latitude", "last"), longitude=("longitude", "last"),
        generators=("generator_id", "size"), retired_mw=("nameplate_mw", "sum"),
        first_retirement=("retirement_year", "min"), last_retirement=("retirement_year", "max"))
    if sites[["latitude", "longitude"]].isna().any().any():
        raise ValueError("Missing Texas retirement coordinates")
    sites = gpd.GeoDataFrame(sites.reset_index(), crs=4326,
                             geometry=gpd.points_from_xy(sites.longitude, sites.latitude))
    labels, _ = read_legend(path.with_name("colormap_fig2.txt"))
    with rasterio.open(path) as src:
        points = sites.to_crs(src.crs).geometry
        rows, cols = rasterio.transform.rowcol(src.transform, points.x, points.y)
        rows, cols = np.asarray(rows), np.asarray(cols)
        inside = (rows >= 0) & (rows < src.height) & (cols >= 0) & (cols < src.width)
        sites["cell_id"] = np.where(inside, rows * src.width + cols, -1)
        sites["raster_class"] = [v[0] for v in src.sample(zip(points.x, points.y))]
    sites["max_unit_mwe"] = sites.raster_class.map(
        {k: int(labels[k].split()[1].removesuffix("MWe")) for k in range(1, 10)}).fillna(0).astype(int)
    sites["limit_mwe"] = sites[["retired_mw", "max_unit_mwe"]].min(axis=1)
    sites["screen"] = np.select(
        [sites.retired_mw == 0, sites.max_unit_mwe == 0, sites.limit_mwe < 50],
        ["missing capacity", "unclassified or constrained cell",
         "below smallest modeled SMR"], default="candidate")
    return sites.to_crs(5070)


def options(sites, tech, args):
    sizes = tech[tech.technology.isin(["SMR", "LWR"])]
    if args.technology != "all":
        sizes = sizes[sizes.technology == args.technology]
    if args.unit_mwe != "all":
        sizes = sizes[sizes.max_unit_mwe == int(args.unit_mwe)]
    choices = sites.merge(sizes[["technology", "max_unit_mwe"]].rename(
        columns={"max_unit_mwe": "unit_mwe"}), how="cross")
    choices = choices[choices.unit_mwe <= choices.limit_mwe].copy()
    if choices.empty:
        raise ValueError("No coal sites fit the selected LWR or SMR")
    choices["unit_count"] = (choices.limit_mwe // choices.unit_mwe).astype(int)
    choices["capacity_mwe"] = choices.unit_mwe * choices.unit_count
    choices["unused_mwe"] = choices.limit_mwe - choices.capacity_mwe
    # Match the statewide grid and tract calculations at the same cell center.
    with rasterio.open(args.input) as src:
        x, y = rasterio.transform.xy(src.transform, choices.cell_id // src.width,
                                     choices.cell_id % src.width)
        choices.geometry = gpd.GeoSeries(gpd.points_from_xy(x, y), index=choices.index,
                                         crs=src.crs).to_crs(5070)
    rates, voltage = cost_inputs(args.costs, args.cost_region)
    priced = price_connections(choices, transmission_lines(args.system), rates, voltage,
                               args.routing_factor)
    if args.max_distance_miles:
        priced = priced[priced.distance_miles <= args.max_distance_miles]
    if priced.empty:
        raise ValueError("No coal sites within connection distance")
    return priced.reset_index(drop=True)


def draw(sites, tracts, args):
    fig = Figure(figsize=(8, 6.6), facecolor="white")
    ax = fig.add_axes([.025, .09, .95, .78])
    outline = tracts.geometry.union_all(method="coverage").simplify(500)
    gpd.GeoSeries([outline]).plot(ax=ax, color="#edf1f3", edgecolor="#82949e", linewidth=.65)
    for label, color, valid in [("Fits LWR or SMR", "#13867e", True),
                                ("Constrained or too small", "#516373", False)]:
        subset = sites[sites.screen.eq("candidate") == valid]
        ax.scatter(subset.geometry.x, subset.geometry.y, color=color, s=45,
                   edgecolor="white", linewidth=.65, label=label)
    ax.set_axis_off()
    fig.text(.06, .93, "Texas coal generator retirements", fontsize=17, weight="bold")
    fig.text(.06, .885, "EIA-860   /   2001–2025     •     Updated with October 2026 EIA-860M", fontsize=10)
    fig.legend(loc="lower center", ncol=3, frameon=False, bbox_to_anchor=(.5, .045), fontsize=9)
    fig.text(.5, .03, "One point per plant. Only retired generators contribute capacity. Nearby points can overlap.",
             ha="center", fontsize=8)
    for fmt in (["pdf", "png"] if args.figure_format == "both" else [args.figure_format.lower()]):
        fig.savefig(args.output / f"coal_retirements.{fmt}", dpi=300)


def generate(args):
    args.output.mkdir(exist_ok=True, parents=True)
    sites = inventory(args.input)
    sites.drop(columns="geometry").to_csv(args.output / "plants.csv", index=False)
    names = ["Conservative", "Moderate", "Advanced"] if args.scenario == "all" else [args.scenario]
    cases = {name: benchmarks(args.projection_year, name, args.recovery_years,
                               atb_input=args.atb_input, reactor_mapping=args.reactor_mapping)
             for name in names}
    fleet = None
    for year, tracts in annual_eligibility("input_data/itc_input_data"):
        if args.ec_year not in ("all", str(year)):
            continue
        if fleet is None:
            draw(sites, tracts, args)
            fleet = options(sites, cases[names[0]], args)
        fields = ["tract_geoid", "energy_community_eligible", "eligibility_category", "geometry"]
        frame = fleet.sjoin(tracts[fields], predicate="within", how="left").drop(columns="index_right")
        if frame.index.has_duplicates:
            raise ValueError("Ambiguous coal plant tract")
        for name, tech in cases.items():
            folder = args.output / f"{args.projection_year}_{name}_{args.recovery_years}yr"
            folder.mkdir(exist_ok=True)
            result = frame.drop(columns="geometry").copy()
            apply_reuse(result, reuse_case(tech, name), result.energy_community_eligible,
                        args.grid_cost_source)
            result.to_csv(folder / f"options_{year}.csv", index=False)
            curve = result.sort_values("unit_mwe", ascending=False).drop_duplicates("cell_id")
            curve = curve.sort_values(["optimal_lcoe", "plant_id"])
            curve["cumulative_screened_mwe"] = curve.capacity_mwe.cumsum()
            curve.to_csv(folder / f"supply_curve_{year}.csv", index=False)
            print(name, year, len(curve), "plants,", curve.capacity_mwe.sum(), "MWe", folder)
