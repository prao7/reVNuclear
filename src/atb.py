"""Import NLR Electricity ATB 2025 v2 and match nuclear benchmarks to Texas classes."""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

FOLDER = Path("input_data/nuclear_economics")
ATB = "atb_2025_v2_nuclear.csv"
KEY = ["core_metric_variable", "core_metric_case", "crpyears"]
METRICS = {
    "OCC": "overnight_usd_kw", "CFC": "construction_finance_usd_kw",
    "GCC": "grid_usd_kw", "CAPEX": "capex_usd_kw", "CF": "capacity_factor",
    "Fixed O&M": "fixed_om_usd_kw_year", "Variable O&M": "variable_om_usd_mwh",
    "Fuel": "fuel_usd_mwh", "Heat Rate": "heat_rate_mmbtu_mwh",
    "FCR": "fixed_charge_rate", "LCOE": "lcoe_usd_mwh",
    "CRF": "capital_recovery_factor", "WACC Real": "wacc_real",
    "WACC Nominal": "wacc_nominal", "Debt Fraction": "debt_fraction",
    "Inflation Rate": "inflation_rate", "Tax Rate (Federal and State)": "tax_rate",
    "Interest During Construction - Nominal": "construction_interest_nominal",
    "Interest Rate Nominal": "interest_nominal", "Calculated Interest Rate Real": "interest_real",
    "Rate of Return on Equity Nominal": "roe_nominal",
    "Calculated Rate of Return on Equity Real": "roe_real",
}


def extract(source):
    raw = pd.read_parquet(source, filters=[("technology", "=", "Nuclear")])
    if len(raw) != 23436 or not raw.atb_year.eq(2025).all():
        raise ValueError("Expected the 2025 v2 ATBe nuclear release")

    def wide(rows, keys):
        return rows.pivot(index=keys, columns="core_metric_parameter", values="value").reset_index()

    # Asterisks denote shared financing parameters across technologies or scenarios.
    finance = raw[raw.techdetail == "*"]
    common = wide(finance[finance.scenario == "*"], KEY)
    by_scenario = KEY + ["scenario"]
    specific = wide(finance[finance.scenario != "*"], by_scenario)
    data = wide(raw[raw.techdetail != "*"], by_scenario + ["techdetail"])
    # FCR is repeated at both levels. Require the two values to agree.
    data = data.merge(specific, on=by_scenario + ["FCR"], validate="many_to_one")
    data = data.merge(common, on=KEY, validate="many_to_one")
    if len(data) != 1674 or data.drop(columns="GCC").isna().any().any():
        raise ValueError("Incomplete ATB scenario matrix")
    if not data.GCC.isna().equals(data.techdetail.eq("Nuclear - Microreactor")):
        raise ValueError("Unexpected ATB grid cost coverage")
    np.testing.assert_allclose(data.CAPEX, data.OCC + data.CFC + data.GCC.fillna(0))
    lcoe = ((data.CAPEX * data.FCR + data["Fixed O&M"]) / (8.76 * data.CF)
            + data["Variable O&M"] + data.Fuel)
    np.testing.assert_allclose(lcoe, data.LCOE, atol=1e-8)
    data["dollar_year"] = 2023
    return data.rename(columns={**METRICS, "core_metric_variable": "projection_year",
                                "core_metric_case": "financial_case", "crpyears": "recovery_years",
                                "techdetail": "atb_technology"})


def benchmarks(year=2030, scenario="Moderate", recovery_years=60, financial_case="R&D",
               folder=FOLDER, *, atb_input=None, reactor_mapping=None):
    """Return one benchmark per Stage 1 size, retaining the ATB reference size."""
    data = pd.read_csv(atb_input or folder / ATB)
    selected = data[(data.projection_year == year) & (data.scenario == scenario)
                    & (data.recovery_years == recovery_years)
                    & (data.financial_case == financial_case)]
    mapping = pd.read_csv(reactor_mapping or folder / "reactor_mapping.csv")
    result = mapping.merge(selected, on="atb_technology", validate="many_to_one")
    if len(result) != len(mapping) or result.max_unit_mwe.duplicated().any():
        raise ValueError("Missing ATB case or duplicate reactor sizes")
    result["capex_ex_grid_usd_kw"] = result.capex_usd_kw - result.grid_usd_kw.fillna(0)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--import-parquet", type=Path, help="Refresh the input CSV from ATBe.parquet")
    parser.add_argument("--year", type=int, default=2030)
    parser.add_argument("--scenario", choices=["Conservative", "Moderate", "Advanced"], default="Moderate")
    parser.add_argument("--recovery-years", type=int, choices=[20, 30, 60], default=60)
    parser.add_argument("--case", choices=["R&D", "R&D + TC"], default="R&D")
    args = parser.parse_args()
    if args.import_parquet:
        extract(args.import_parquet).to_csv(FOLDER / ATB, index=False)
    result = benchmarks(args.year, args.scenario, args.recovery_years, args.case)
    print(f"{args.year} | {args.scenario} | {args.recovery_years} years | {args.case} | 2023 USD")
    print(result[["technology", "max_unit_mwe", "reference_mwe", "overnight_usd_kw",
                  "capex_ex_grid_usd_kw", "lcoe_usd_mwh"]].round(2).to_string(index=False))


if __name__ == "__main__":
    main()
