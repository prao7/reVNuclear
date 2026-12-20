# Nuclear Supply Curves
This is the public repository for creating supply curves for Nuclear Reactors. A test case is first created for the Texas ERCOT system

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
