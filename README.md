# Nuclear Supply Curves
This is the public repository for creating supply curves for Nuclear Reactors. A test case is first created for the Texas ERCOT system

## Run the Texas economic screen

From the repository root install `requirements.txt`. The local TAMU JSON must be present. The first run needs internet access unless the Census ZIP is already cached.

```sh
python3 -m src.cli --supply-curve --stage 4 --scenario all
python3 -m src.cli --supply-curve --stage 4 --scenario Moderate --ec-year 2026
python3 -m src.cli --supply-curve --stage 3 --ec-year 2026
python3 -m src.cli --supply-curve --config scenario_template.csv
```

Stage 4 rebuilds the candidates, connections and eligibility joins directly from input files. The default case is 2030 Moderate with a 60-year recovery period. Use `--scenario all` for Conservative, Moderate and Advanced, or choose one. Each case has a folder under `outputs/supply_curve/stage4/`, for example `2030_Moderate_60yr/`. Stage 3 alone exports the eligibility map and spatial data. Both cover the Texas raster, including places outside ERCOT.

Copy [scenario_template.csv](scenario_template.csv) and edit `selected_value` for a Stage 3 or 4 run. Use a separate `output_dir` per case to keep prior files separate. Explicit CLI paths, stage and eligibility year override CSV selections. Run standalone stages 1 and 2 with CLI flags. Nested assignments, network capacity limits and least-cost routing are future scenarios.

The only policy selection is `ec_year`. Use `all` to compare 2023–2026 geographic designations against the same ATB projection and credit assumptions. These are counterfactual geography comparisons. The model assumes enhanced credit eligibility, fixed real policy terms and no phaseout. It does not predict future law or determine a project's eligibility.

## Stage 3 and 4 methods

All model costs use **constant 2023 USD**. The [reference inputs](input_data/nuclear_economics/federal_policy_reference.csv) retain the source years. [BLS annual U.S. city average CPI-U](https://www.bls.gov/regions/mid-atlantic/data/ConsumerPriceIndexAnnualandSemiAnnual_Table.htm) converts 2019 transmission prices by 304.702 / 255.657 and the 2025 production credit by 304.702 / 321.943. ATB already uses 2023 dollars. The scenario records the factors and policy inputs in `scenario.json`.

1. Assign each original grid cell center to its 2020 census tract. Either statistical-area or coal-closure qualification gives a single bonus. Brownfields are excluded. Cells with zero or multiple matches retain unknown eligibility. Stage 4 assumes standard credits without a geographic bonus there and flags them as `unresolved`.
2. Start with ATB R&D financing. Apply the [coal-to-nuclear savings](#coal-to-nuclear-retirement-screen) to qualifying cells before comparing credits. Replace generic grid CAPEX with the Stage 2 cost per kW. The `atb` option retains the published allowance and `none` removes it. Only financed reactor capital enters the modeled investment credit basis. The full project pays annualized grid costs. Construction financing is included once.
3. Use the [NLR ATB equations](https://atb.nlr.gov/electricity/2025/equations_%26_variables) and [2025 v2 workbook](https://data.openei.org/files/8759/2025_v2_Workbook_11-11-2026.xlsx), Nuclear rows 218–230 and Tax Credits rows 43–44. Recover tax × discounted depreciation as `D = 1 − (1 − tax) × FCR / CRF`. For effective ITC fraction `i`, use `CRF × (1 − D × (1 − i/2) − i) / (1 − tax)` on reactor capital. Assume 96% ITC and 97% PTC proceeds after transfer discounts. Financing stays fixed at R&D across alternatives, so results can differ from the embedded ATB tax case.
4. Assume a 30% ITC or 40% with the bonus. Use the enhanced 2025 PTC reference of $30/MWh in nominal 2025 USD, equivalent to $28.3934/MWh in 2023 USD, with a 10% relative bonus. Multiply the retained production credit by `CRF / CRF_10 / (1 − tax)` at real WACC to levelize ten years of credits. See [IRS Notice 2025-38](https://www.irs.gov/irb/2025-38_IRB), [Notice 2026-39](https://www.irs.gov/irb/2026-27_irb) and [energy community guidance](https://www.irs.gov/credits-deductions/frequently-asked-questions-for-energy-communities).
5. Choose the lowest LCOE among no credit, ITC and PTC. Federal savings compare with no credit. Bonus savings compare with the same site's best option without the geographic bonus.

## Reading a Stage 4 supply map

The statewide Texas raster is a proxy for ERCOT. Each ATB case and energy community release has **one map**. Color shows minimum net LCOE for one reactor at the cell's largest mapped size. The credit comparison never substitutes a cheaper smaller design. The default includes one Stage 2 connection, and the lines show modeled bus pairs. The fixed log color scale spans 20–1,000 in 2023 USD/MWh. The data retain the full range.

- `site_cost_YEAR.tif` has two bands on the source grid. Band 1 is selected MWe. Band 2 is net 2023 USD/MWh. Outside the source mask both bands are missing. Excluded, unclassified and filtered cells have zero selected capacity and undefined generation cost. PDF and PNG are views of the same map.
- `economics_YEAR.parquet` stores the candidate geometry, site limit, selected capacity, connection, subsidy, alternative credit costs and net annualized cost. `optimal_lcoe` is net USD/MWh. `net_annual_cost_usd` is annual MWh times net LCOE.
- `supply_curve_YEAR.csv` orders the mapped cells by net cost, with a cumulative sum of screened MWe. Each location appears once. The sum is a screening scenario only. Adjacent candidate cells may overlap, and grid headroom and site footprints have not been assessed.
- `alternatives_YEAR.parquet` contains separate SMR and MMR configurations keyed by `cell_id` and `unit_mwe`. Join on `cell_id` to recover geography. These mutually exclusive options do not contribute to mapped or cumulative capacity.
- `site_summary.csv` in the output root summarizes the current invocation. Case folders include `atb_case.csv` and `scenario.json`.

### Whole-unit alternatives

Each cell's maximum rating serves as a hypothetical aggregate site limit. For each smaller SMR or MMR design, compute `unit_count = floor(max_unit_mwe / unit_mwe)` and retain configurations with at least two units. A 1,600 MWe cell fits six 250 MWe SMRs, leaving 100 MWe unused. Only homogeneous fleets are evaluated. This is a capacity screen and does not establish physical multi-unit feasibility.

One shared connection is sized to installed MWe, using the next configured spur class for intermediate totals. Its cost per kW divides the shared expenditure by installed kW. Annual generation uses the same installed capacity. The ATB benchmark, financing and subsidy comparison follow the smaller design's family. No extra multi-unit discount or premium is assumed. Equal installed capacity within a family can therefore yield identical LCOE for different counts.

```python
import pandas as pd
from pathlib import Path

case = Path("outputs/supply_curve/stage4/2030_Moderate_60yr")
options = pd.read_parquet(case / "alternatives_2026.parquet")
cell = options.loc[options.max_unit_mwe == 1600, "cell_id"].iloc[0]
print(options.loc[options.cell_id == cell,
                  ["unit_mwe", "unit_count", "capacity_mwe", "unused_mwe", "optimal_lcoe"]])
```

## Stage 1 technical supply curve

From the repository root, install the dependencies and run the statewide Texas screen.

```sh
python3 -m pip install -r requirements.txt
python3 -m src.cli --supply-curve
```

Stage 1 assumes the mapped class is the largest suitable unit at each cell. It assigns that rating once and excludes constraints, unclassified values and no-data cells. The default input is `input_data/land_exclusion_data/tx_data/texas.tif`. Override it with `--input PATH` and keep the legend alongside the raster.

Results go to `outputs/supply_curve/stage1/` unless you pass `--output PATH`.

- `candidate_cells.parquet` stores source cell centers, reactor classes and maximum ratings. The zero-based cell ID is row × raster width + column.
- `supply_curve.csv` counts each maximum rating separately. The cumulative count includes all cells at or above that rating. Its percentage uses only the classified candidates as the denominator.
- `siting_map` and `supply_curve` are saved as PDFs and 600 dpi PNGs. The map percentages include all non-missing cells, including constrained cells.

Adjacent cells can represent competing locations for a single project. This stage measures siting opportunities. Estimating buildable MW or costs requires further assumptions about project footprints, grid connections and economics.

## Stage 2 transmission interconnection costs

```sh
python3 -m src.cli --supply-curve --stage 2
```

This command builds the Stage 1 candidates from the raster and uses the local TAMU BasePV JSON. Select a different system with `--system PATH`, a different cost folder with `--costs PATH`, or an output directory with `--output PATH`. The default output is `outputs/supply_curve/stage2/`.

Lopez, A., Pinchuk, P., Gleason, M., Cole, W., et al. (2024). *Solar Photovoltaics and Land-Based Wind Technical Potential and Supply Curves for the Contiguous United States: 2023 Edition*. NREL/TP-6A20-87843, §2.4. The two CSVs retain all four regional columns in 2019 US dollars. The report uses Southeast estimates as a proxy for ERCOT. These are renewable project screening assumptions applied here to nuclear candidates.

| Source | Input | Units |
| --- | --- | --- |
| [Table 9, Regional Substation Upgrade Costs](https://docs.nlr.gov/docs/fy24osti/87843.pdf#page=30) | [Substation upgrades](input_data/interconnection_costs/table9_substation_2019_usd.csv) | USD per connection |
| [Table 5, Regional Baseline Transmission Costs](https://docs.nlr.gov/docs/fy24osti/87843.pdf#page=22) | [Baseline line construction](input_data/interconnection_costs/table5_line_2019_usd_per_mile.csv) | USD per mile, pastureland baseline |

The [reactor scenario](input_data/interconnection_costs/reactor_spur_scenario.csv) assigns the proposed spur voltage independently of the existing bus voltage. This study assumes 69 kV through 100 MWe, 230 kV at 250 MWe and 500 kV above 400 MWe. The source jumps from 400 MW to >1,500 MW, so the 500 and 1,000 MWe assignments are extrapolations. No current reactor class uses 138 kV.

For each cell, select the nearest active line endpoint at or above the spur voltage by straight-line distance in EPSG:5070. Charge both tables at the spur voltage. A 69 kV spur can therefore connect to a modeled 115 or 161 kV bus. The estimate excludes separate voltage conversion, routing, terrain adjustments, reinforcement and available injection capacity. It applies no distance cutoff or ERCOT boundary mask.

- `substation_cost` maps the fixed Table 9 amount. `interconnection_cost` maps (fixed USD + miles × USD/mile) divided by maximum unit kW. Both include modeled transmission lines and export to PDF and PNG.
- `connections.parquet` retains candidate IDs, projected centers, POI bus IDs, both voltages, miles and itemized costs. `cost_summary.csv` reports medians by reactor size. All modeled costs use 2023 USD.

## Nuclear economics inputs for Stage 4

Mirletz, B., et al. *2025 Annual Technology Baseline (ATB) Cost and Performance Data for Electricity Generation Technologies*, National Laboratory of the Rockies (NLR), [OEDI submission 8759](https://data.openei.org/submissions/8759), Electricity v2.0.0. See [nuclear assumptions](https://atb.nlr.gov/electricity/2025/nuclear) and [definitions and dollar year](https://atb.nlr.gov/electricity/2025/definitions).

The [nuclear input CSV](input_data/nuclear_economics/atb_2025_v2_nuclear.csv) contains 1,674 combinations of three technologies, 2030–2060 projection years, Conservative/Moderate/Advanced scenarios, 20/30/60-year capital recovery periods and two financial cases. Monetary values use 2023 USD. Rates and capacity factors are fractions. The ATB describes early commercial offerings. Its scenarios should not be relabeled FOAK or NOAK.

```sh
python3 -m src.atb --year 2030 --scenario Moderate --recovery-years 60 --case 'R&D'
```

These are repository defaults. The [reactor mapping](input_data/nuclear_economics/reactor_mapping.csv) applies the same per-kW and per-MWh parameters within each family. This is a screening assumption. The ATB does not supply nine size-specific cost estimates.

| Raster family | Unit sizes (MWe) | ATB benchmark | Reference MWe |
| --- | --- | --- | ---: |
| MMR | 1, 10, 20 | Microreactor | 6.2 |
| SMR | 50, 100, 250, 500 | Small | 300 |
| LWR | 1,000, 1,600 | Large | 1,000 |

Use `src.atb.benchmarks()` to join a selected case to Stage 2 on `technology` and `max_unit_mwe`. For site-specific incentives start from `R&D`. The separate `R&D + TC` series already includes an ITC. Keep the ATB projection year independent of the energy community map year.

The reference LCOE in USD/MWh equals `(CAPEX × FCR + fixed O&M) / (8.76 × CF) + variable O&M + fuel`. CAPEX already includes construction financing and the generic grid cost where reported. Stage 4 uses `capex_ex_grid_usd_kw` plus Stage 2 costs already in 2023 USD. The microreactor grid field is blank in the source and its CAPEX equals overnight cost plus construction financing. The CLI reports original ATB LCOE for comparison. It does not apply site costs or local tax credits.

To rebuild the input, download the [versioned ATBe.parquet](https://oedi-data-lake.s3.amazonaws.com/ATB/electricity/parquet/2025/v2.0.0/ATBe.parquet) and run `python3 -m src.atb --import-parquet /path/to/ATBe.parquet`. The importer checks the capital cost components and reproduces reported LCOE for every case.

## Map Texas nuclear siting availability

The [Texas siting raster](input_data/land_exclusion_data/tx_data/texas.tif) is based on data from L’Her, G. F., Kemp, R. S., Bazilian, M. D. & Deinert, M. R. (2024). [Potential for small and micro modular reactors to electrify developing regions](https://www.nature.com/articles/s41560-024-01512-y). *Nature Energy*, **9**, 725–734. [doi:10.1038/s41560-024-01512-y](https://doi.org/10.1038/s41560-024-01512-y).

With the dependencies in `requirements.txt` installed, run from the repository root.

```sh
python3 -m src.land_exclusions --input input_data/land_exclusion_data/tx_data/texas.tif
```

The command also accepts the containing `tx_data` directory. It reads `colormap_fig2.txt` alongside the GeoTIFF and writes `supply_availability.pdf`, a 600 dpi PNG and a CSV of class counts to `outputs/land_exclusions/`. Change the destination with `--output PATH`.

The map groups constraint counts in gray and preserves the nine reactor colors. Code 11 has no entry in the supplied legend and remains unclassified. The CSV retains each code separately. Percentages use all original cells except no-data cells (999). Only the display grid is reprojected, using nearest-neighbor resampling. Cell shares do not measure land area or buildable capacity.

## Map the TAMU ERCOT transmission network

Install `requirements.txt` and select one local PowerSystems JSON in `input_data/TAMU_ERCOT_Model/`. The matching validation descriptors describe the schema. The model files are excluded from Git.

```sh
python3 -m src.transmission --input input_data/TAMU_ERCOT_Model/tamu_DA_LVLr_BasePV_sys.json
```

This command runs independently of the ITC analysis. It caches the same Census boundary ZIP and writes a PDF, a 600 dpi PNG and `lines.parquet` under `outputs/transmission/<system name>/`. Use `--output PATH` to change the parent directory.

Each Line references an Arc, which identifies the two buses. The map treats bus `ext.x` and `ext.y` as longitude and latitude and draws straight connections in EPSG:5070. These segments show connectivity only. They cannot establish physical rights-of-way or routing distances. Parallel circuits share one segment on the map and retain individual rows in GeoParquet. Ratings use the model's system base. Transformers are separate components and are excluded.

## Generate Texas energy community maps

Run from the repository root with Python 3.12.

```sh
python3 -m pip install -r requirements.txt
python3 -m src.itc --input input_data/itc_input_data
```

Pass the parent folder containing all four year directories to `--input`. The first run downloads [2020 Texas census tract boundaries](https://www2.census.gov/geo/tiger/TIGER2020/TRACT/tl_2020_48_tract.zip) from the Census Bureau. For offline runs, place the ZIP in `input_data/geographic_data/` alongside the ITC data directory.

The command writes four annual GeoParquet files, seven comparison PNGs and a vector PDF to `outputs/itc/`. Use `--output PATH` to change the destination. For publication, use `eligibility_category.pdf` (7.2 × 9.3 inches, embedded fonts) or `eligibility_category.png` (600 dpi). The maps cover all of Texas, including areas outside ERCOT. Percentages count tracts, regardless of land area. The legend applies current credit rates to historical geographic snapshots for comparison. It excludes brownfields and other bonuses.

Each GeoDataFrame contains one row per Texas census tract in EPSG:5070. County status applies to all tracts in that county. Coal closures apply only to the listed tracts. The separate fossil fuel employment threshold is a diagnostic, with missing values for 2025 and 2026 because the IRS tables here only report qualifying statistical areas.

```python
import geopandas as gpd

tx = gpd.read_parquet("outputs/itc/tx_2026.parquet")
eligible = tx.loc[tx.energy_community_eligible]
```

To build the frames directly in Python without writing files, use
`dict(annual_eligibility("input_data/itc_input_data"))` after importing
`annual_eligibility` from `src.itc_eligibility`.

## ITC input data

The [2023](input_data/itc_input_data/2023/) and [2024](input_data/itc_input_data/2024/) energy community archives came from NETL EDX.

U.S. Department of Energy (DOE), National Energy Technology Laboratory (NETL), Interagency Working Group on Coal & Power Plant Communities & Economic Revitalization (IWG), U.S. Department of the Treasury, *IRA Energy Community Data Layers*, 4/3/2023, <https://edx.netl.doe.gov/dataset/ira-energy-community-data-layers>

The 2025 and 2026 CSVs were extracted from the national tables in the IRS Internal Revenue Bulletin. Each link below opens the CSV for the cited appendix.

| IRS source | Statistical areas | Effective from | Coal-closure additions |
| --- | --- | --- | --- |
| [Notice 2025-31, Bulletin 2025-28](https://www.irs.gov/irb/2025-28_IRB) | [Appendix 3](input_data/itc_input_data/2025/msa_nmsa_eligibility.csv) | June 23, 2025 | [Appendix 4](input_data/itc_input_data/2025/coal_closure_additions.csv) |
| [Notice 2026-39, Bulletin 2026-27](https://www.irs.gov/irb/2026-27_irb) | [Appendix 1](input_data/itc_input_data/2026/msa_nmsa_eligibility.csv) | June 9, 2026 | [Appendix 2](input_data/itc_input_data/2026/coal_closure_additions.csv) |

Use the **statistical-area list** in effect on the date being modeled. Each file replaces the previous list and includes counties and county equivalents that qualify under either IRS geographic grouping (vintage).

For **coal closures**, start with 2024 NETL tracts where at least one of `Mine_Closure`, `Generator_Closure`, or `Adjacent_to_Closure` is `Yes`. Add the 2025 tracts for the 2025 list and both years’ additions for the 2026 list. The IRS supplied the `Reason` column only in 2026, so it is blank in 2025.

Read `geoid_county_2020` (5 digits) and `geoid_tract_2020` (11 digits) as text to preserve leading zeros.

## Coal-to-nuclear retirement screen

```sh
python3 -m src.cli --supply-curve --c2n --scenario Moderate --ec-year 2026
python3 -m src.cli --supply-curve --c2n --scenario all --ec-year all
```

Stage 4 automatically prices reuse at cells containing retired coal units, including the smaller fleet alternatives. The optional `--c2n` command above runs just the retirement analysis and writes a separate `c2n/` directory. Its results overlap the statewide curve. Never add the two capacity totals together.

### National EIA inputs

Run `python3 -m src.eia860` to rebuild the two national Parquet files. The importer caches each original ZIP under [raw](input_data/eia860/raw/) and reads the generator and plant schedules from the [EIA-860 annual releases for 2001–2025](https://www.eia.gov/electricity/data/eia860/). It supplements those 25 filings with the [October 2026 EIA-860M workbook](https://www.eia.gov/electricity/data/eia860m/), a preliminary operating and retirement update. The reporting window begins in 2001. Some filings also record earlier retirements.

- [coal_history.parquet](input_data/eia860/coal_history.parquet) retains primary coal fuel codes ANT, BIT, LIG, SUB, WC, RC and SC by report year. The 2026 observations use the October snapshot. Monthly operating and retired sheets are normalized to OP and RE. Proposed and canceled generators are excluded.
- [retired_coal.parquet](input_data/eia860/retired_coal.parquet) retains only the latest observed status for each plant ID and generator ID across all fuels when that status is RE and the primary fuel is coal. This preserves retirements that disappear from later filings and excludes later fuel conversions and reactivations under the same ID. An absent record alone never establishes retirement. Changes to generator identifiers can affect historical matching. Eight retired records lack coordinates, all outside Texas.

The extracts contain 37,242 coal observations across 1,880 distinct generator keys. The latest-status screen identifies 946 retired keys across 397 plants nationally. Texas has 18 retired generators totaling 8,170.4 MW. Run `python3 -m unittest discover -s tests` to check the inputs, retirement selection and investment adjustments.

### Applying the cost reduction

[2025 Electricity ATB, Nuclear, Table 11](https://atb.nlr.gov/electricity/2025/nuclear) gives potential overnight capital cost reductions for reuse of existing coal infrastructure. The [input CSV](input_data/nuclear_economics/atb_2025_c2n_table11.csv) stores positive savings fractions.

| Reactor family | Conservative | Moderate | Advanced |
| --- | ---: | ---: | ---: |
| Large | 15% | 20% | 25% |
| SMR | 17% | 26% | 34% |

- `plants.csv` and the retirement map cover every Texas plant with at least one reported retired coal unit. Sum only retired generator nameplate MW per plant, including partial closures. Scheduled retirements and operating units contribute zero. The cell containing the plant coordinate determines the siting limit. A shared cell gets at most one project and cannot pool separate plant IDs.
- `options_YEAR.csv` compares identical whole-unit fleets capped by the smaller of the retired MW and mapped capacity. `supply_curve_YEAR.csv` selects the largest fitting design per cell. Stage 4 retains its original mapped capacity and applies savings only if the entire selected project fits within retired MW. Both runs price transmission and determine policy eligibility at the cell center. A retirement does not automatically confer a tax bonus.
- Subtract the matching fraction of overnight cost from reactor capital, hold construction financing, grid charges and operating costs fixed, then recompute the credit choice. Table 11 supplies no MMR reduction. Compare `reference_capex_usd_kw` with `capex_usd_kw` and `reference_lcoe` with `optimal_lcoe`. The savings columns are `occ_savings_usd_kw` and `savings_usd_mwh`, in 2023 USD.
- The statewide screen finds 18 retired units at 10 Texas plants. Seven cells fit 1,650 MWe in total. Sandow No 5 falls in a constrained cell. Oklaunion and Norit fall below the smallest modeled SMR. These results assume potential reuse. The model cannot verify site availability, asset condition, cooling, licensing, remediation or transferable interconnection rights.
