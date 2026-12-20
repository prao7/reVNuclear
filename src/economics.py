"""Constant-2023-dollar screening economics and annual energy community joins."""
import json

import numpy as np
import pandas as pd
from rasterio.features import rasterize

from .atb import FOLDER, benchmarks
from .interconnection import POLICY, cost_inputs, price_connections
from .itc_eligibility import annual_eligibility
from .land_exclusions import read_legend
from .land_exclusions_data_layer import read_supply_classes
from .supply_curve import candidate_cells
from .transmission import transmission_lines


def credit_fcr(crf, base_fcr, tax, itc):
    # Recover discounted depreciation from the no-credit ATB project finance factor.
    tax_pvd = 1 - (1 - tax) * base_fcr / crf
    return crf * (1 - tax_pvd * (1 - itc / 2) - itc) / (1 - tax)


def model_costs(sites, tech, grid_source):
    """Precompute both eligibility states. Only reactor investment receives ITC."""
    a = tech.set_index("max_unit_mwe").loc[sites.max_unit_mwe].reset_index(drop=True)
    if not a.technology.equals(sites.technology) or not a.dollar_year.eq(2023).all():
        raise ValueError("ATB mapping or dollar year mismatch")
    grid = {"stage2": sites.usd_per_kw, "atb": a.grid_usd_kw.fillna(0), "none": 0}[grid_source]
    generation = 8.76 * a.capacity_factor
    capex = a.capex_ex_grid_usd_kw
    fcr = a.fixed_charge_rate
    sites["annual_mwh"] = generation * sites.max_unit_mwe * 1000
    sites["reactor_usd_kw"] = capex
    sites["grid_usd_kw"] = grid
    sites["capex_usd_kw"] = capex + grid
    sites["grid_lcoe"] = grid * fcr / generation
    base = ((sites.capex_usd_kw * fcr + a.fixed_om_usd_kw_year) / generation
            + a.variable_om_usd_mwh + a.fuel_usd_mwh)
    sites["base_lcoe"] = base
    crf = a.capital_recovery_factor
    crf10 = a.wacc_real / (1 - (1 + a.wacc_real) ** -POLICY.ptc_years)
    ptc = POLICY.ptc_2025_usd_mwh * POLICY.cpi_2023 / POLICY.cpi_2025
    cases = []
    for bonus in (0, 1):
        rate = POLICY.itc + bonus * POLICY.itc_bonus
        production = ptc * (1 + bonus * POLICY.ptc_bonus)
        adjusted = credit_fcr(crf, fcr, a.tax_rate, rate * POLICY.itc_retained)
        itc_cost = base - capex * (fcr - adjusted) / generation
        ptc_cost = base - production * POLICY.ptc_retained * crf / crf10 / (1 - a.tax_rate)
        cases.append(pd.DataFrame(dict(itc_rate=rate, ptc_usd_mwh=production,
                                       itc_lcoe=itc_cost, ptc_lcoe=ptc_cost,
                                       optimal_lcoe=np.minimum.reduce([base, itc_cost, ptc_cost]))))
    return cases


def annual_results(sites, grid, transform, crs, years):
    tract_ids = None
    for year, tracts in annual_eligibility("input_data/itc_input_data"):
        if year not in years:
            continue
        if tract_ids is None:
            # Rasterize by cell center on the original grid. Flag overlapping matches.
            from rasterio.enums import MergeAlg
            shapes = tracts.to_crs(crs).geometry
            ids = rasterize(zip(shapes, range(1, len(shapes)+1)), grid.shape,
                            transform=transform, dtype="int32")
            hits = rasterize(shapes, grid.shape, transform=transform,
                             merge_alg=MergeAlg.add, dtype="uint8")
            ids[hits != 1] = 0
            tract_ids = pd.Series(ids[sites.row, sites.col]).map(
                dict(enumerate(tracts.tract_geoid, 1)))
        fields = ["county_geoid", "statistical_area_eligible", "coal_closure_eligible",
                  "energy_community_eligible", "eligibility_category"]
        result = sites.copy()
        result["tract_geoid"] = tract_ids
        result["ec_year"] = year
        result = result.join(tracts.set_index("tract_geoid")[fields], on="tract_geoid")
        yield year, result


def fleet_options(sites, mapping, lines, rates, scenario, args):
    """Price each single-design fleet once per location, independent of policy."""
    options = []
    for unit in mapping.itertuples():
        if unit.technology not in ("MMR", "SMR"):
            continue
        fleet = sites.loc[sites.max_unit_mwe >= 2 * unit.max_unit_mwe].copy()
        if fleet.empty:
            continue
        fleet["technology"] = unit.technology
        fleet["unit_mwe"] = unit.max_unit_mwe
        fleet["unit_count"] = fleet.max_unit_mwe // unit.max_unit_mwe
        fleet["capacity_mwe"] = fleet.unit_count * unit.max_unit_mwe
        fleet["unused_mwe"] = fleet.max_unit_mwe - fleet.capacity_mwe
        # Reuse a shared POI only where the aggregate spur class is unchanged.
        voltage = scenario.sort_index().reindex(fleet.capacity_mwe, method="bfill").to_numpy()
        changed = voltage != fleet.spur_kv
        if changed.any():
            revised = price_connections(fleet.loc[changed], lines, rates, scenario, args.routing_factor)
            fleet.loc[changed, revised.columns] = revised
        fleet["usd_per_kw"] = fleet.connection_usd / (1000 * fleet.capacity_mwe)
        if args.max_distance_miles:
            fleet = fleet[fleet.distance_miles <= args.max_distance_miles]
        options.append(fleet.drop(columns=["geometry", "row", "col", "raster_class"]))
    return options


def cost_lookup(tech):
    """Compute reactor-only credit economics once per design and bonus state."""
    reactor = tech[["technology", "max_unit_mwe"]].copy()
    reactor["usd_per_kw"] = 0.
    cases = model_costs(reactor, tech, "none")
    reactor["grid_factor"] = tech.fixed_charge_rate / (8.76 * tech.capacity_factor)
    reactor["atb_grid"] = tech.grid_usd_kw.fillna(0)
    reactor["capacity_factor"] = tech.capacity_factor
    return reactor.set_index("max_unit_mwe"), [
        c.set_index(tech.max_unit_mwe) for c in cases]


def evaluate(frame, lookup, eligible, source):
    """Apply size-specific economics and annualize one shared connection."""
    reactor, cases = lookup
    size = frame.unit_mwe
    bonus = eligible.to_numpy(dtype=bool, na_value=False)
    grid = {"stage2": frame.usd_per_kw, "atb": size.map(reactor.atb_grid), "none": 0.}[source]
    frame["grid_usd_kw"] = grid
    frame["grid_lcoe"] = grid * size.map(reactor.grid_factor)
    frame["reactor_usd_kw"] = size.map(reactor.reactor_usd_kw)
    frame["capex_usd_kw"] = frame.grid_usd_kw + frame.reactor_usd_kw
    frame["annual_mwh"] = frame.capacity_mwe * 8760 * size.map(reactor.capacity_factor)
    frame["base_lcoe"] = size.map(reactor.base_lcoe) + frame.grid_lcoe
    for field in ["itc_rate", "ptc_usd_mwh", "itc_lcoe", "ptc_lcoe"]:
        frame[field] = np.where(bonus, size.map(cases[1][field]), size.map(cases[0][field]))
        if field.endswith("_lcoe"):
            frame[field] += frame.grid_lcoe
    choices = frame[["base_lcoe", "itc_lcoe", "ptc_lcoe"]].to_numpy()
    frame["preferred_credit"] = pd.Categorical.from_codes(choices.argmin(axis=1), ["None", "ITC", "PTC"])
    frame["optimal_lcoe"] = choices.min(axis=1)
    frame["bonus_savings"] = np.where(bonus, size.map(cases[0].optimal_lcoe)
                                       + frame.grid_lcoe - frame.optimal_lcoe, 0.)
    frame["federal_savings"] = frame.base_lcoe - frame.optimal_lcoe
    frame["net_annual_cost_usd"] = frame.annual_mwh * frame.optimal_lcoe
    frame["bonus_status"] = np.select([eligible.isna(), bonus], ["unresolved", "eligible"], default="standard")


def reuse_case(tech, name):
    rates = pd.read_csv(FOLDER / "atb_2025_c2n_table11.csv", index_col="technology")[name]
    adjusted = tech.copy()
    discount = adjusted.overnight_usd_kw * adjusted.technology.map(rates).fillna(0)
    adjusted["capex_ex_grid_usd_kw"] -= discount
    return cost_lookup(tech), cost_lookup(adjusted), rates


def apply_reuse(frame, case, eligible, source):
    """Reprice qualifying designs, keeping grid charges and credit geography fixed."""
    baseline, reuse, rates = case
    evaluate(frame, baseline, eligible, source)
    match = frame.capacity_mwe.le(frame.retired_mw) & frame.technology.isin(rates.index)
    frame["occ_reduction"] = frame.technology.map(rates).where(match, 0.)
    frame["reference_capex_usd_kw"] = frame.capex_usd_kw
    frame["reference_lcoe"] = frame.optimal_lcoe
    frame["reference_credit"] = frame.preferred_credit
    if match.any():
        subset = frame.loc[match].copy()
        evaluate(subset, reuse, eligible.loc[match], source)
        for col in subset.columns:
            if not subset[col].equals(frame[col].loc[match]):
                frame.loc[match, col] = subset[col]
    frame["occ_savings_usd_kw"] = frame.reference_capex_usd_kw - frame.capex_usd_kw
    frame["savings_usd_mwh"] = frame.reference_lcoe - frame.optimal_lcoe


def save_fleets(options, lookup, eligibility, source, path):
    import pyarrow as pa
    import pyarrow.parquet as pq
    from contextlib import ExitStack

    with ExitStack() as stack:
        writer = None
        for fleet in options:
            result = fleet.copy()
            apply_reuse(result, lookup, eligibility.loc[result.index], source)
            table = pa.Table.from_pandas(result, preserve_index=False)
            if writer is None:
                writer = stack.enter_context(pq.ParquetWriter(path, table.schema, compression="zstd"))
            writer.write_table(table)
        if writer is None:
            pd.DataFrame(columns=["cell_id", "unit_mwe", "unit_count", "capacity_mwe",
                                  "unused_mwe", "optimal_lcoe"]).to_parquet(path, index=False)


def save_curve(result, path):
    ranked = result.sort_values(["optimal_lcoe", "cell_id"])
    curve = ranked[["cell_id", "technology", "capacity_mwe", "preferred_credit", "optimal_lcoe",
                    "capex_usd_kw", "occ_savings_usd_kw"]].copy()
    curve["cumulative_screened_mwe"] = curve.capacity_mwe.cumsum()
    curve.rename(columns={"optimal_lcoe": "optimal_2023_usd_mwh"}).to_csv(
        path, index=False, float_format="%.8f")


def generate(args):
    from .economic_maps import draw_site, draw_eligibility
    from .interconnection import display_grid
    years = list(range(2023, 2027)) if args.ec_year == "all" else [int(args.ec_year)]
    grid, transform, crs = read_supply_classes(args.input)
    labels, _ = read_legend(args.input.with_name("colormap_fig2.txt"))
    sites = candidate_cells(grid, transform, crs, labels)
    if args.technology != "all":
        sites = sites[sites.technology == args.technology]
    if args.unit_mwe != "all":
        sites = sites[sites.max_unit_mwe == int(args.unit_mwe)]
    if sites.empty:
        raise ValueError("No candidates for the selected technology and unit size")
    lines = transmission_lines(args.system)
    rates, scenario = cost_inputs(args.costs, args.cost_region)
    sites = price_connections(sites, lines, rates, scenario, args.routing_factor)
    if args.max_distance_miles:
        sites = sites[sites.distance_miles <= args.max_distance_miles]
    sites = sites.reset_index(drop=True)
    if sites.empty:
        raise ValueError("No candidates within the requested connection distance")
    args.output.mkdir(parents=True, exist_ok=True)
    pixels, extent = display_grid(sites, grid, transform, crs, resolution=600)
    runs = {}
    if args.stage == 4:
        from .c2n import inventory
        # One project per cell. Multiple plant IDs cannot pool their interconnections.
        retired = inventory(args.input).groupby("cell_id").retired_mw.max()
        sites["retired_mw"] = sites.cell_id.map(retired).fillna(0.)
        names = ["Conservative", "Moderate", "Advanced"] if args.scenario == "all" else [args.scenario]
        for name in names:
            tech = benchmarks(args.projection_year, name, args.recovery_years,
                              atb_input=args.atb_input, reactor_mapping=args.reactor_mapping)
            folder = args.output / f"{args.projection_year}_{name}_{args.recovery_years}yr"
            folder.mkdir(parents=True, exist_ok=True)
            tech.to_csv(folder / "atb_case.csv", index=False)
            (folder / "scenario.json").write_text(json.dumps(
                dict(settings=dict(vars(args), scenario=name), reference=POLICY.to_dict(),
                     dollar_year=2023), default=str, indent=2) + "\n")
            runs[name] = (folder, reuse_case(tech, name))
        options = fleet_options(sites, tech, lines, rates, scenario, args)
        print(f"{len(sites):,} cells and {sum(map(len, options)):,} alternatives per case", flush=True)
    stats = []
    for year, annual in annual_results(sites, grid, transform, crs, years):
        if args.stage == 3:
            annual.to_parquet(args.output / f"eligibility_{year}.parquet", index=False)
            draw_eligibility(args, annual, lines, pixels, extent, year)
            continue
        for name, (folder, lookup) in runs.items():
            result = annual.copy()
            result["unit_mwe"] = result["capacity_mwe"] = result.max_unit_mwe
            result["unit_count"] = 1
            apply_reuse(result, lookup, result.energy_community_eligible, args.grid_cost_source)
            result.to_parquet(folder / f"economics_{year}.parquet", index=False)
            save_curve(result, folder / f"supply_curve_{year}.csv")
            save_fleets(options, lookup, result.energy_community_eligible,
                        args.grid_cost_source, folder / f"alternatives_{year}.parquet")
            draw_site(args, result, lines, grid, transform, crs, pixels, extent, name,
                      year, folder / f"site_cost_{year}")
            stats.append(dict(scenario=name, year=year, candidate_cells=len(result),
                              alternatives=sum(map(len, options)), unmatched=result.tract_geoid.isna().sum(),
                              eligible=result.energy_community_eligible.sum(),
                              median_2023_usd_mwh=result.optimal_lcoe.median(),
                              ITC=result.preferred_credit.eq("ITC").sum(),
                              PTC=result.preferred_credit.eq("PTC").sum()))
            print(name, year, folder, flush=True)
            del result
    if stats:
        pd.DataFrame(stats).to_csv(args.output / "site_summary.csv", index=False)
