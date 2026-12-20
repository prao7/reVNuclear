"""Texas energy community snapshots, one row per 2020 census tract."""
from pathlib import Path
from zipfile import ZipFile

import geopandas as gpd
import pandas as pd

from .geography import texas_boundary

TRACT = "geoid_tract_2020"
COUNTY = "geoid_county_2020"
RULES = {
    "mine_closure": "Mine closure",
    "generator_closure": "Generating unit retirement",
    "adjacent_to_closure": "Directly adjoining",
}


def read_texas(path, key):
    if path.suffix == ".zip":
        with ZipFile(path) as archive:
            member, = [n for n in archive.namelist() if n.endswith(".csv")]
            with archive.open(member) as stream:
                encoding = "cp1252" if path.name == "Coal_Closures_EnergyComm_v2024_1.zip" else "utf-8"
                data = pd.read_csv(stream, dtype=str, encoding=encoding)
    else:
        data = pd.read_csv(path, dtype=str)
    if not data[key].str.fullmatch(r"\d{11}" if key == TRACT else r"\d{5}", na=False).all():
        raise ValueError(f"Invalid {key} in {path}")
    return data[data[key].str.startswith("48")].set_index(key, verify_integrity=True)


def texas_tracts(root, inventory):
    path = texas_boundary(root.parent)
    frame = gpd.read_file(path, columns=["GEOID"]).set_index("GEOID", verify_integrity=True)
    frame.index.name = "tract_geoid"
    if not frame.index.symmetric_difference(inventory.index).empty:
        raise ValueError("Census tracts do not match the 2024 NETL Texas inventory")
    frame["county_geoid"] = frame.index.str[:5]
    frame["county_name"] = inventory["County_Name"]
    return frame.to_crs(5070)


def annual_eligibility(input_dir):
    """Yield (release year, Texas GeoDataFrame) for 2023 through 2026."""
    root = Path(input_dir)
    inventory = read_texas(root / "2024/Coal_Closures_EnergyComm_v2024_1.zip", TRACT)
    base = texas_tracts(root, inventory)
    for year in range(2023, 2027):
        folder = root / str(year)
        frame = base.copy()
        frame["year"] = year
        if year <= 2024:
            msa = ("MSA_NMSA_EC_FFE_Status_v2023_3.zip" if year == 2023
                   else "MSA_NMSA_EC_FFE_v2024_1.zip")
            counties = read_texas(folder / msa, COUNTY)
            qualifying = counties.index[counties.ec_qual_status.eq("Yes")]
            ffe = counties.index[counties.ffe_qual_status.eq("Yes")]
            frame["ffe_eligible"] = frame.county_geoid.isin(ffe).astype("boolean")
            raw = (read_texas(folder / "ira_coal_closure_energy_comm_2023v2.zip", TRACT)
                   if year == 2023 else inventory)
            # NETL publishes complete snapshots. Unlisted tracts have no closure.
            coal = raw[["Mine_Closure", "Generator_Closure", "Adjacent_to_Closure"]].eq("Yes")
            coal.columns = list(RULES)
        else:
            counties = read_texas(folder / "msa_nmsa_eligibility.csv", COUNTY)
            qualifying = counties.index[counties[["eligible_vintage_1", "eligible_vintage_2"]]
                                        .eq("YES").any(axis=1)]
            frame["ffe_eligible"] = pd.Series(pd.NA, index=base.index, dtype="boolean")
            additions = read_texas(folder / "coal_closure_additions.csv", TRACT)
            for key, label in RULES.items():
                new = additions.index[additions.Tract_Type.str.contains(label, regex=False)]
                coal[key] = coal[key] | coal.index.isin(new)
            if not additions.index.isin(coal.index[coal.any(axis=1)]).all():
                raise ValueError(f"Unmatched coal closure in {year}")

        if not counties.index.isin(base.county_geoid).all() or not coal.index.isin(base.index).all():
            raise ValueError(f"Unmatched Texas identifiers in {year}")
        frame[list(RULES)] = coal.reindex(base.index, fill_value=False)
        frame["statistical_area_eligible"] = frame.county_geoid.isin(qualifying)
        frame["coal_closure_eligible"] = frame[list(RULES)].any(axis=1)
        frame["energy_community_eligible"] = (
            frame.statistical_area_eligible | frame.coal_closure_eligible
        )
        frame["eligibility_category"] = (
            frame.statistical_area_eligible.astype(int) + 2 * frame.coal_closure_eligible
        ).map({0: "Neither", 1: "Statistical area", 2: "Coal closure", 3: "Both"})
        yield year, frame.reset_index()
