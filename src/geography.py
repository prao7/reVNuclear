"""Shared Census boundary cache for Texas maps."""
from pathlib import Path
from urllib.request import urlretrieve
from zipfile import ZipFile

BOUNDARY = "tl_2020_48_tract.zip"


def texas_boundary(data_dir):
    path = Path(data_dir) / "geographic_data" / BOUNDARY
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        url = f"https://www2.census.gov/geo/tiger/TIGER2020/TRACT/{BOUNDARY}"
        temp = path.with_suffix(".part")
        urlretrieve(url, temp)
        with ZipFile(temp) as archive:
            if archive.testzip():
                raise ValueError("Corrupt Census archive")
        temp.replace(path)
    return path
