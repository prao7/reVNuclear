"""Build national coal generator history from annual EIA-860 and latest 860M."""
from io import BytesIO
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from urllib.request import urlretrieve
from zipfile import ZipFile

from dbfread import DBF
import pandas as pd
from python_calamine import CalamineWorkbook

FOLDER = Path("input_data/eia860")
RAW = FOLDER / "raw"
BASE = "https://www.eia.gov/electricity/data/"
COAL = {"ANT", "BIT", "LIG", "SUB", "WC", "RC", "SC"}
KEY = ["plant_id", "generator_id"]
FIELDS = {
    "plant_id": "PLNTCODE PLANTCODE PLANTID",
    "plant_name": "PLNTNAME PLANTNAME", "county": "CNTYNAME COUNTY",
    "state": "PLNTSTATE STATE PLANTSTATE", "ba": "BALANCINGAUTHORITYCODE",
    "latitude": "LATITUDE", "longitude": "LONGITUDE",
    "generator_id": "GENCODE GENERATORID", "status": "STATUS",
    "nameplate_mw": "NAMEPLATE NAMEPLATECAPACITYMW",
    "fuel": "ENSOURCE1 ENERGYSOURCE1 ENERGYSOURCECODE",
    "retirement_year": "RETIREYEAR RETIREMENTYEAR",
    "retirement_month": "RETIREMNTH RETIREMONTH RETIREMENTMONTH",
}
NAMES = {alias: key for key, names in FIELDS.items() for alias in names.split()}


def fetch(relative):
    path = RAW / Path(relative).name
    if not path.exists():
        temp = path.with_suffix(".part")
        urlretrieve(BASE + relative, temp)
        with ZipFile(temp) as archive:
            if archive.testzip():
                raise ValueError(f"Corrupt {relative}")
        temp.replace(path)
    return path


def table(rows):
    for header in rows:
        columns = {i: NAMES[key] for i, label in enumerate(header)
                   if (key := re.sub("[^A-Z0-9]", "", str(label).upper())) in NAMES}
        if "plant_id" in columns.values():
            break
    else:
        raise ValueError("Missing plant ID header")
    frame = pd.DataFrame(([row[i] for i in columns] for row in rows), columns=columns.values())
    frame["plant_id"] = pd.to_numeric(frame.plant_id, errors="coerce")
    frame = frame.dropna(subset="plant_id").copy()
    frame["plant_id"] = frame.plant_id.astype(int)
    for col in frame.columns.drop("plant_id"):
        frame[col] = frame[col].astype("string").str.strip().replace("", pd.NA)
    return frame


def read_member(archive, pattern, sheets):
    name, = [n for n in archive.namelist() if re.match(pattern, n, re.I)]
    data = archive.read(name)
    if name.lower().endswith(".dbf"):
        with NamedTemporaryFile(suffix=".dbf") as f:
            f.write(data)
            f.flush()
            db = DBF(f.name, encoding="latin1")

            def rows():
                yield db.field_names
                for row in db:
                    yield list(row.values())

            return table(rows())
    book = CalamineWorkbook.from_filelike(BytesIO(data))
    return pd.concat([table(book.get_sheet_by_index(i).iter_rows()) for i in sheets],
                     ignore_index=True)


def snapshot(year):
    if year == 2026:
        book = CalamineWorkbook.from_path(str(fetch("eia860m/xls/october_generator2026.xlsx")))
        frame = pd.concat([table(book.get_sheet_by_name(sheet).iter_rows()).assign(status=status)
                           for sheet, status in [("Operating", "OP"), ("Retired", "RE")]],
                          ignore_index=True)
    else:
        prefix = "archive/" if year < 2025 else ""
        with ZipFile(fetch(f"eia860/{prefix}xls/eia860{year}.zip")) as archive:
            plants = read_member(archive, r"^(2_+)?plant", [0])
            units = read_member(archive, r"^(3_1_)?gen", [0, 2] if year >= 2009 else [0])
        units = units[~units.status.isin(["IP", "CN"])]
        frame = units.drop(columns=plants.columns.intersection(units.columns).drop("plant_id")).merge(
            plants.drop_duplicates("plant_id"), how="left", on="plant_id", validate="many_to_one")
    frame["generator_id"] = frame.generator_id.str.upper().str.replace(r"^(\d+)\.0$", r"\1", regex=True)
    frame["fuel"] = frame.fuel.str.upper()
    for col in ["latitude", "longitude", "nameplate_mw", "retirement_year", "retirement_month"]:
        if col in frame:
            frame[col] = pd.to_numeric(frame[col], errors="coerce").astype(float)
    frame["report_year"] = year
    return frame


def retired_units(history):
    """A later active or non-coal record supersedes an earlier retirement."""
    current = history.sort_values("report_year", kind="stable").drop_duplicates(KEY, keep="last")
    return current[current.fuel.isin(COAL) & current.status.eq("RE")].copy()


def build():
    RAW.mkdir(parents=True, exist_ok=True)
    frames = []
    for year in range(2001, 2027):
        frame = snapshot(year)
        coal = frame[frame.fuel.isin(COAL)]
        print(year, len(coal), coal.status.value_counts().to_dict(), coal.state.isna().sum(), flush=True)
        if coal.empty or coal[KEY].isna().any().any():
            raise ValueError(f"Invalid coal inventory in {year}")
        frames.append(frame)
    history = pd.concat(frames, ignore_index=True)
    coal = history[history.fuel.isin(COAL)].drop_duplicates()
    if coal.duplicated(["report_year", *KEY]).any():
        raise ValueError("Conflicting coal records for the same year and generator")
    coal.to_parquet(FOLDER / "coal_history.parquet", index=False)
    retired_units(history).to_parquet(FOLDER / "retired_coal.parquet", index=False)


if __name__ == "__main__":
    build()
