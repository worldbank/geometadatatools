import os
import warnings
from datetime import datetime
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pyproj
import rasterio
from rasterio.errors import RasterioError

from .geospatial_schema_elements import (
    bounds_to_geoelement,
    get_bounding_box_from_raster_file_coords,
    layer_level_geographic_element_in_wgs84_from_gdf,
    transform_raster_coords_to_wgs84,
    vector_bounds_in_wgs84,
)
from .read_datafile import file_to_geodf, is_text, iter_attribute_batches, vector_layer_info


def _is_categorical(gdf, col) -> bool:
    """Determines if a column is categorical based on the proportion of unique values.

    Args:
        gdf (GeoDataFrame): The GeoDataFrame containing the column.
        col (str): The name of the column to check.

    Returns:
        bool: True if the column is categorical, False otherwise.
    """
    unique_count = gdf[col].nunique()
    non_null_count = gdf[col].notna().sum()
    return bool(unique_count <= 100 and unique_count < non_null_count)


def _summarize_column(gdf, col, categorical_allow_list: list[str], categorical_deny_list: list[str]) -> dict:
    """Summarizes a column in a GeoDataFrame.

    Args:
        gdf (GeoDataFrame): The GeoDataFrame containing the column to summarize.
        col (str): The name of the column to summarize.
        categorical_allow_list (list): List of columns to treat as categorical.
        categorical_deny_list (list): List of columns to ignore as categorical.

    Returns:
        dict: A dictionary containing the summary of the column.
    """
    sub_analysis = {}
    sub_analysis["valid"] = int(gdf[col].notna().sum())  # convert to into from np.int64 so it can be serialized
    if sub_analysis["valid"] == 0:
        return sub_analysis
    if (
        (is_text(gdf[col]) or pd.api.types.is_integer_dtype(gdf[col]))
        and (_is_categorical(gdf, col) or col in categorical_allow_list)
        and col not in categorical_deny_list
    ):
        frequencies = gdf[col].value_counts().to_frame().sort_index()
        frequencies["percentage"] = frequencies / frequencies.sum() * 100
        sub_analysis["frequencies"] = frequencies.to_dict("index")
        sub_analysis["data_dictionary"] = gdf[col].dropna().unique().tolist()
        sub_analysis["number_of_categories"] = len(sub_analysis["data_dictionary"])
    elif col in categorical_deny_list and col in categorical_allow_list:
        warnings.warn(
            f"Column {col} is in the deny list but is also in the allow list. Consider removing it from one or the other.",
            stacklevel=2,
        )
    elif col in categorical_allow_list:
        warnings.warn(
            f"Column {col} is not categorical, it's {gdf[col].dtype} but is in the allow list. Consider removing it from the allow list.",
            stacklevel=2,
        )
    elif pd.api.types.is_numeric_dtype(gdf[col]):
        # calculate basic statistics
        sub_analysis["summary_statistics"] = {
            "mean": float(gdf[col].mean()),
            "median": float(gdf[col].median()),
            "std_dev": float(gdf[col].std()),
            "min": float(gdf[col].min()),
            "max": float(gdf[col].max()),
        }

    return sub_analysis


def band_stats(dataset: rasterio.DatasetReader, band_index: int) -> dict:
    """Summarize a specific band of a raster dataset.

    Args:
        dataset (rasterio.DatasetReader): The open raster dataset.
        band_index (int): Index of the band to summarize.

    Returns:
        dict: Dictionary containing band statistics and metadata.

    Raises:
        ValueError: If the dataset does not have this band.
    """
    if band_index not in dataset.indexes:
        raise ValueError(f"Band {band_index} does not exist. Available bands: {list(dataset.indexes)}")

    try:
        with warnings.catch_warnings():
            # rasterio replaces statistics() by stats(), but that returns zeros if the band has no valid pixels
            warnings.filterwarnings("ignore", message=r"statistics\(\) will be removed")
            stats = dataset.statistics(band_index, approx=False)
        summary = {"min": stats.min, "max": stats.max, "mean": stats.mean, "std_dev": stats.std}
    except RasterioError as e:
        warnings.warn(f"Failed to get statistics for band {band_index}: {e}", UserWarning, stacklevel=2)
        summary = dict.fromkeys(["min", "max", "mean", "std_dev"])

    return {
        "band_index": band_index,
        "summary_statistics": summary,
        "metadata": dataset.tags(band_index),
        "nodata_value": dataset.nodatavals[band_index - 1],
        "unit_type": dataset.units[band_index - 1] or "",
        # what is a RasterColorTable?
    }


def get_file_size(filepath: str | Path) -> dict:
    """Function to get the file size in a human readable format.

    Parameters:
    filepath (str): Path to the file.

    Returns:
    dict: Dictionary with the file size and the unit.
    """
    file_size = os.path.getsize(filepath)
    if file_size < 1024:
        return {"size": file_size, "unit": "bytes", "bytes": file_size}
    if file_size < 1024 * 1024:
        return {"size": file_size / 1024, "unit": "KB", "bytes": file_size}
    if file_size < 1024 * 1024 * 1024:
        return {"size": file_size / (1024 * 1024), "unit": "MB", "bytes": file_size}
    return {"size": file_size / (1024 * 1024 * 1024), "unit": "GB", "bytes": file_size}


def get_file_analytics(filepath: str | Path) -> dict:
    """Function to get the file analytics of a file.

    Args:
        filepath (str): Path to the file.

    Returns:
        dict: Dictionary with the file analytics.

    Raises:
        FileNotFoundError: If the file does not exist.
    """
    # assert file_type in ["raster", "vector"], "file_type must be either 'raster' or 'vector'"
    if isinstance(filepath, str):
        filepath = Path(filepath)
    if not filepath.exists():
        raise FileNotFoundError(f"The file {filepath} does not exist.")
    return_dict = {}
    file_size = get_file_size(filepath)
    return_dict["file_size"] = file_size
    return_dict["file_name"] = filepath.name
    # extension
    return_dict["file_extension"] = filepath.suffix
    # creation date
    return_dict["creation_date"] = datetime.fromtimestamp(filepath.stat().st_ctime).strftime("%Y-%m-%d %H:%M:%S")
    # modification date
    return_dict["modification_date"] = datetime.fromtimestamp(filepath.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
    # last access date
    return_dict["last_access_date"] = datetime.fromtimestamp(filepath.stat().st_atime).strftime("%Y-%m-%d %H:%M:%S")
    return return_dict


def layer_stats(d: gpd.GeoDataFrame | rasterio.DatasetReader, file_type: str) -> dict:
    """Function to get the top level statistics of a GeoDataFrame.

    Args:
        d (GeoDataFrame|rasterio.DatasetReader): The GeoDataFrame or raster dataset to analyze.
        file_type (str): The type of the file. Can be 'vector' or 'raster'.

    Returns:
        dict: A dictionary containing the top level statistics.
    """
    assert file_type in ["vector", "raster"], "type must be either 'vector' or 'raster'"
    # bounding_box = gdf.total_bounds
    # # Create a dictionary with the bounding box coordinates
    # bounding_box_dict = {
    #     "minx": float(bounding_box[0]),
    #     "miny": float(bounding_box[1]),
    #     "maxx": float(bounding_box[2]),
    #     "maxy": float(bounding_box[3]),
    # }
    # check if gdf has an attribute named "crs"
    if file_type == "vector" and hasattr(d, "crs"):
        # get name of layer
        geographic_element = layer_level_geographic_element_in_wgs84_from_gdf(d)
        return {"rows": len(d), "columns": len(d.columns), **geographic_element}
    if file_type == "vector":
        return {"rows": len(d), "columns": len(d.columns)}
    return {"rows": d.height, "columns": d.width}


def file_level_raster_stats(dataset: rasterio.DatasetReader) -> dict:
    """Get top-level statistics of a raster dataset.

    Args:
        dataset (rasterio.DatasetReader): The open raster dataset.

    Returns:
        dict: Dictionary containing the number of bands, rows, columns, and projection.
    """
    width = dataset.width
    height = dataset.height

    # bounding box
    bounding_box_dict = get_bounding_box_from_raster_file_coords(dataset, band_index=1, data_only=False)
    wgs94_bounding_box_corners = transform_raster_coords_to_wgs84(dataset, bounding_box_dict)

    return {
        "bands": dataset.count,
        "rows": height,
        "cols": width,
        **dataset.tags(),
        "native_coordinate_bounds": bounding_box_dict,
        "wgs84_coordinate_bounds": wgs94_bounding_box_corners,
    }


def get_gdf_analytics(
    gdf: gpd.GeoDataFrame, categorical_allow_list: list[str], categorical_deny_list: list[str]
) -> dict:
    """Analyzes the variables in a GeoDataFrame.

    Args:
        gdf (GeoDataFrame): The GeoDataFrame to analyze.
        categorical_allow_list (list): List of columns to treat as categorical.
        categorical_deny_list (list): List of columns to ignore as categorical.

    Returns:
        dict: A dictionary containing the analysis of the variables.
    """
    analysis = {}
    # analysis["file"] = get_file_analytics(filepath, "vector")

    analysis["layer"] = layer_stats(gdf, "vector")

    analysis["feature_types"] = {col: str(dtype) for col, dtype in gdf.dtypes.items()}

    features = {}
    for col in gdf.columns:
        if col != "geometry":
            features[col] = _summarize_column(gdf, col, categorical_allow_list, categorical_deny_list)
    analysis["feature_statistics"] = features

    return analysis


def get_vector_layer_analytics(
    filepath: str | Path, layer_name: str, categorical_allow_list: list[str], categorical_deny_list: list[str]
) -> tuple[pyproj.CRS | None, dict]:
    """Analyzes a vector layer like get_gdf_analytics, but without loading the whole layer into memory.

    The geometry is never loaded, and large layers are read a few columns at a time.

    Args:
        filepath (str or Path): The path to the vector file.
        layer_name (str): The name of the layer to analyze.
        categorical_allow_list (list): List of columns to treat as categorical.
        categorical_deny_list (list): List of columns to ignore as categorical.

    Returns:
        tuple: The CRS of the layer (or None) and the analysis, as returned by get_gdf_analytics.
    """
    filepath = Path(filepath)
    info = vector_layer_info(filepath, layer_name)
    fields = [str(field) for field in info["fields"]]
    if len(set(fields)) != len(fields):
        # Fields that share a name can't be read separately
        gdf = file_to_geodf(filepath, layer_name)
        return getattr(gdf, "crs", None), get_gdf_analytics(gdf, categorical_allow_list, categorical_deny_list)

    has_geometry = info["geometry_type"] is not None
    crs = pyproj.CRS.from_user_input(info["crs"]) if has_geometry and info["crs"] else None
    layer = {"rows": int(info["features"]), "columns": len(fields) + int(has_geometry)}
    if has_geometry:
        bounds = vector_bounds_in_wgs84(info["total_bounds"], crs)
        if bounds:
            layer.update(bounds_to_geoelement(bounds))

    feature_types = {}
    features = {}
    for df in iter_attribute_batches(filepath, layer_name, fields, layer["rows"]):
        for col in df.columns:
            feature_types[col] = str(df[col].dtype)
            features[col] = _summarize_column(df, col, categorical_allow_list, categorical_deny_list)
    if has_geometry:
        feature_types["geometry"] = "geometry"

    return crs, {"layer": layer, "feature_types": feature_types, "feature_statistics": features}


def get_raster_analytics(dataset: rasterio.DatasetReader, layer_name_or_band_index: str | int) -> dict:
    """Analyzes the variables in a raster dataset.

    Args:
        dataset (rasterio.DatasetReader): The open raster dataset.
        layer_name_or_band_index (None|str|int, optional): The name of the layer or band index to read from the file.
            If None, the first layer or band will be used.

    Returns:
        dict: A dictionary containing the analysis of the variables.
    """
    analysis = {}

    # features = {}
    # if layer_name_or_band_index is None:
    #     for band_index in range(1, dataset.RasterCount + 1):
    #         features[f"{band_index}"] = _summarize_band(dataset, band_index)
    # else:
    #     features[f"{layer_name_or_band_index}"] = _summarize_band(dataset, layer_name_or_band_index)
    analysis["feature_statistics"] = band_stats(dataset, layer_name_or_band_index)

    return analysis
