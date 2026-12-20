"""Command-line entry point for the reVNuclear supply curve."""
import argparse
import csv
import math
from pathlib import Path

from .supply_curve import generate


def settings(path):
    with path.open(encoding="utf-8-sig") as stream:
        rows = list(csv.DictReader(stream))
    values = {r["parameter"]: r["selected_value"].strip() for r in rows}
    if len(values) != len(rows):
        raise ValueError("Duplicate scenario parameter")
    if values["assignment"] != "largest" or values["connection_method"] != "nearest_compatible":
        raise ValueError("Only largest-size assignment and nearest_compatible are implemented")
    if values.get("headroom_file"):
        raise ValueError("Capacity constraints are not implemented")
    return values


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--supply-curve", action="store_true", required=True)
    parser.add_argument("--c2n", action="store_true", help="Separate Stage 4 coal retirement screen")
    parser.add_argument("--config", type=Path, help="Edited copy of scenario_template.csv")
    parser.add_argument("--stage", type=int, choices=range(1, 5))
    parser.add_argument("--system", type=Path)
    parser.add_argument("--costs", type=Path)
    parser.add_argument("--input", type=Path, help="Texas GeoTIFF with adjacent colormap_fig2.txt")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--scenario", choices=["Conservative", "Moderate", "Advanced", "all"])
    parser.add_argument("--ec-year", choices=["2023", "2024", "2025", "2026", "all"])
    args = parser.parse_args()
    try:
        c = settings(args.config or Path("scenario_template.csv"))
        args.stage = args.stage or (int(c["stage"]) if args.config else None)
        if args.c2n:
            if args.stage not in (None, 4):
                raise ValueError("--c2n requires Stage 4")
            args.stage = 4
        args.stage = args.stage or 1
        if args.stage not in range(1, 5):
            raise ValueError("Expected stage 1–4")
        args.input = args.input or Path(c["raster"])
        args.system = args.system or Path(c["system_dir"]) / c["system"]
        args.costs = args.costs or Path(c["cost_dir"])
        args.output = args.output or (Path(c["output_dir"]) if args.config else
                                      Path(f"outputs/supply_curve/stage{args.stage}"))
        args.ec_year = args.ec_year or c["ec_year"]
        if args.stage < 3 and args.config:
            raise ValueError("Scenario files apply to stages 3 and 4. Run stages 1 and 2 with CLI flags.")
        if args.stage == 1:
            generate(args.input, args.output)
        elif args.stage == 2:
            from .interconnection import generate_interconnection
            generate_interconnection(args.input, args.system, args.costs, args.output)
        else:
            from .economics import generate as economic_run
            args.scenario = args.scenario or c["scenario"]
            for key in ("case_name", "cost_region", "technology", "unit_mwe",
                        "atb_input", "reactor_mapping", "grid_cost_source",
                        "figure_format", "transmission_overlay"):
                setattr(args, key, c[key])
            args.projection_year = int(c["projection_year"])
            args.recovery_years = int(c["recovery_years"])
            args.routing_factor = float(c["routing_factor"])
            args.max_distance_miles = float(c["max_distance_miles"] or "inf")
            if not math.isfinite(args.routing_factor) or args.routing_factor < 1:
                raise ValueError("routing_factor must be finite and at least one")
            if not args.max_distance_miles > 0:
                raise ValueError("max_distance_miles must be positive")
            if not c["max_distance_miles"]:
                args.max_distance_miles = None
            for value, options in [
                (args.scenario, ("Conservative", "Moderate", "Advanced", "all")),
                (args.ec_year, ("all", "2023", "2024", "2025", "2026")),
                (args.transmission_overlay, ("true", "false")),
                (args.grid_cost_source, ("stage2", "atb", "none")),
                (args.figure_format, ("PNG", "PDF", "both")),

            ]:
                if value not in options:
                    raise ValueError(f"Expected one of {options}, got {value}")
            if args.c2n:
                from .c2n import generate as coal_run
                args.output = args.output / "c2n"
                coal_run(args)
            else:
                economic_run(args)
    except (OSError, ValueError, KeyError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
