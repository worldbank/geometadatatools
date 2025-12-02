from contextlib import suppress
from pathlib import Path

import fiona
import geopandas as gpd
import pandas as pd
import pyogrio
from osgeo import gdal


def mif_to_gpd(filepath: Path, layer_name_or_band_index: str | int = None) -> gpd.GeoDataFrame:
    """Converts a MapInfo MIF file to a GeoDataFrame.

    Args:
        filepath (str): The path to the MIF file.
        layer_name_or_band_index (str|int, optional): The name of the layer or band index to read from the MIF file.

    Returns:
        geopandas.GeoDataFrame: A GeoDataFrame containing the geometries and attributes
        extracted from the MIF file.
    """
    with fiona.open(filepath, driver="MapInfo File", layer=layer_name_or_band_index) as src:
        # Convert Fiona collection to GeoDataFrame
        return gpd.GeoDataFrame.from_features(src, crs=src.crs)


# def unzip_file(filepath: Path, temp_dir: Path) -> Path:
#     """
#     Unzips a file into a temporary directory and returns the path to the first supported file.

#     Args:
#         filepath (Path): The path to the zip file.
#         temp_dir (Path): The temporary directory to extract files into.

#     Returns:
#         Path: The path to the first supported file.
#     """
#     import zipfile

#     # Unzip the file into the temporary directory
#     with zipfile.ZipFile(filepath, "r") as zip_ref:
#         zip_ref.extractall(temp_dir)

#     # Find the first file with a supported extension
#     list_of_files = [temp_dir / file for file in temp_dir.iterdir() if file.suffix in SUPPORTED_EXTENSIONS]
#     if not list_of_files:
#         raise ValueError(
#             f"No supported files found in the zip file: {filepath}. Supported extensions are {', '.join(SUPPORTED_EXTENSIONS)}"
#         )
#     return list_of_files[0]


def file_to_geodf(filepath: Path | str, layer_name_or_band_index: None | str | int = None) -> gpd.GeoDataFrame:
    """Converts a file to a GeoDataFrame.

    It reads in a vector file (GeoJSON, Shapefile, KML, GPKG, GML, DXF, MIF) or a zip file of a shapefile.


    Args:
        filepath (str or Path): The path to the file to be converted.
        layer_name_or_band_index (str|int, optional): The name of the layer or band index to read from the file.

    Returns:
        geopandas.GeoDataFrame: A GeoDataFrame containing the geometries and attributes
        extracted from the input file.

    Raises:
        FileNotFoundError: If the specified file does not exist.
        NotImplementedError: If the file is a zip file (zip files are not supported).

    Example:
    ```python
    filepath = "path/to/your/file.geojson"
    gdf = file_to_geodf(filepath)
    ```
    """
    if isinstance(filepath, str):
        filepath = Path(filepath)

    if not filepath.exists():
        raise FileNotFoundError(f"The file {filepath} does not exist.")
    if filepath.suffix == ".zip":
        try:
            gdf: gpd.GeoDataFrame = gpd.read_file(filepath, layer=layer_name_or_band_index)
        except pyogrio.errors.DataSourceError as err:
            raise NotImplementedError(
                "Will not read zip files. Please extract the contents of the zip file manually."
            ) from err
    elif filepath.suffix == ".mif":
        gdf: gpd.GeoDataFrame = mif_to_gpd(filepath)
    else:
        gdf: gpd.GeoDataFrame = gpd.read_file(filepath, layer=layer_name_or_band_index)

    for col in gdf.columns:
        if gdf[col].dtype == "object":  # Check if the column is of type object (string)
            with suppress(ValueError, TypeError):
                gdf[col] = pd.to_numeric(gdf[col].str.replace(",", "").str.replace("%", ""), errors="raise")
    return gdf


def file_to_gdal(filepath: Path | str) -> gdal.Dataset:
    """Convert a file to GDAL format.

    Args:
        filepath (str): Path to the input file.

    Returns:
        gdal.Dataset: GDAL dataset object.

    Raises:
        ValueError: If the file cannot be opened.


    """
    # Open the file using GDAL
    dataset = gdal.Open(filepath)

    if dataset is None:
        raise ValueError(f"Could not open file: {filepath}")

    return dataset
