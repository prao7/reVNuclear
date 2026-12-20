#### Author: Pradyumna Rao, <pradyumna.rao@colorado.edu>
# Reviewer: Guillaume L'Her <glher@mines.edu>
import numpy as np
import rasterio

# Define a function to import pixel data from a tif file and store it as a numpy array
def tif_to_numpy(tif_filepath):
    with rasterio.open(tif_filepath) as src:
        # Read the data from the tif file
        data = src.read()
        # If the tif file has multiple bands, combine them into a single numpy array
        if data.ndim > 2:
            data = np.dstack(data)
    return data

# Define a function to extract information and pixel data from a TIF file
def get_tif_info(tif_filepath):
    with rasterio.open(tif_filepath) as src:
        # Extract metadata and pixel data
        metadata = {
            "driver": src.driver,
            "width": src.width,
            "height": src.height,
            "count": src.count,
            "dtype": src.dtypes[0],
            "crs": src.crs,
            "transform": src.transform,
            "bounds": src.bounds
        }
        # Read the data from the tif file
        pixel_data = src.read()
    
    return metadata, pixel_data

def read_supply_classes(path):
    """Read one categorical grid and preserve its declared no-data mask."""
    with rasterio.open(path) as src:
        if src.count != 1 or src.crs is None or src.nodata is None:
            raise ValueError("Expected one georeferenced band with a no-data value")
        return src.read(1, masked=True), src.transform, src.crs
