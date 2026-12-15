import warnings
from collections.abc import Iterator
from contextlib import suppress
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pyogrio
import rasterio
from rasterio.errors import NotGeoreferencedWarning, RasterioIOError

#: Attribute values (rows x columns) read into memory at once when summarizing a vector layer.
MAX_CELLS_PER_READ = 20_000_000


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
    else:
        gdf: gpd.GeoDataFrame = gpd.read_file(filepath, layer=layer_name_or_band_index)

    return convert_numeric_text(gdf)


def is_text(series: pd.Series) -> bool:
    """Whether a column holds text: "object" in pandas 2, "str" in pandas 3.

    Args:
        series (pd.Series): The column to check.

    Returns:
        bool: True if the column holds text.
    """
    return pd.api.types.is_object_dtype(series) or isinstance(series.dtype, pd.StringDtype)


def convert_numeric_text(df: pd.DataFrame) -> pd.DataFrame:
    """Convert text columns that only hold numbers ("1,000", "5%") to numeric columns, in place.

    Args:
        df (pd.DataFrame): The table to convert.

    Returns:
        pd.DataFrame: The same table.
    """
    for col in df.columns:
        if is_text(df[col]):
            with suppress(ValueError, TypeError, AttributeError):
                df[col] = pd.to_numeric(df[col].str.replace(",", "").str.replace("%", ""), errors="raise")
    return df


def vector_layer_info(filepath: Path | str, layer_name: str | None = None) -> dict:
    """Get the field names, CRS, number of features and extent of a vector layer without loading its features.

    Args:
        filepath (str or Path): The path to the vector file.
        layer_name (str, optional): The name of the layer. If None, the first layer is used.

    Returns:
        dict: The result of pyogrio.read_info.
    """
    return pyogrio.read_info(filepath, layer=layer_name, force_feature_count=True, force_total_bounds=True)


def iter_attribute_batches(
    filepath: Path | str, layer_name: str | None, fields: list[str], rows: int, max_cells: int = MAX_CELLS_PER_READ
) -> Iterator[pd.DataFrame]:
    """Read the attributes of a vector layer a few columns at a time, without the geometry.

    Layers with up to max_cells values (rows x columns) are read in one go. Larger layers are read in several passes,
    so that memory use depends on the size of a batch, not on the size of the file.

    Args:
        filepath (str or Path): The path to the vector file.
        layer_name (str): The name of the layer.
        fields (list): The names of the fields to read.
        rows (int): The number of features in the layer.
        max_cells (int): The maximum number of values to hold in memory, at least one full column.

    Yields:
        pd.DataFrame: All rows of the layer for the next batch of fields.
    """
    batch_size = max(1, max_cells // max(1, rows))
    for start in range(0, len(fields), batch_size):
        batch = fields[start : start + batch_size]
        yield convert_numeric_text(gpd.read_file(filepath, layer=layer_name, columns=batch, ignore_geometry=True))


def list_vector_layers(filepath: Path | str) -> list[str]:
    """List the layers of a vector file.

    Args:
        filepath (str or Path): The path to the file.

    Returns:
        list: The layer names. Empty if the file can't be read as vector data, for example because it is a raster.
    """
    try:
        return [str(name) for name in pyogrio.list_layers(filepath)[:, 0]]
    except pyogrio.errors.DataSourceError:
        return []


def open_raster(filepath: Path | str) -> rasterio.DatasetReader:
    """Open a raster file. Close the dataset after use, or open it in a "with" statement.

    Args:
        filepath (str or Path): The path to the raster file.

    Returns:
        rasterio.DatasetReader: The open dataset.

    Raises:
        ValueError: If the file cannot be opened.
    """
    try:
        # Without this option GDAL writes the statistics it computes to an .aux.xml file next to the raster
        with rasterio.Env(GDAL_PAM_ENABLED="NO"), warnings.catch_warnings():
            warnings.simplefilter("ignore", NotGeoreferencedWarning)
            return rasterio.open(filepath)
    except RasterioIOError as e:
        raise ValueError(f"Could not open file: {filepath}") from e
