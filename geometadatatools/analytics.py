import os
import warnings
from datetime import datetime
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import pyproj
from osgeo import gdal

from geometadatatools.utils import get_coord_transformation_to_wgs84

from .geospatial_schema_elements import (
    bounds_to_geoelement,
    layer_level_geographic_element_in_wgs84_from_gdf,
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


def band_stats(dataset: gdal.Dataset, band_index: int) -> dict:
    """Summarize a specific band of a GDAL dataset.

    Args:
        dataset (gdal.Dataset): GDAL dataset object.
        band_index (int): Index of the band to summarize.

    Returns:
        dict: Dictionary containing band statistics and metadata.
    """
    band = dataset.GetRasterBand(band_index)
    if not band:
        return {}

    try:
        band_stats = band.GetStatistics(0, 1)
    except RuntimeError as e:
        warnings.warn(f"Failed to get statistics for band {band_index}: {e}", UserWarning, stacklevel=2)
        band_stats = [None, None, None, None]
    if band_stats is None:
        warnings.warn(f"Band {band_index} has no statistics.", UserWarning, stacklevel=2)
        band_stats = [None, None, None, None]
    band_dict = dict(zip(["min", "max", "mean", "std_dev"], band_stats, strict=True))

    return {
        "band_index": band_index,
        "summary_statistics": band_dict,
        "metadata": band.GetMetadata_Dict(),
        "nodata_value": band.GetNoDataValue(),
        "unit_type": band.GetUnitType(),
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


def layer_stats(d: gpd.GeoDataFrame | gdal.Band, file_type: str) -> dict:
    """Function to get the top level statistics of a GeoDataFrame.

    Args:
        d (GeoDataFrame|gdal.Band): The GeoDataFrame or GDAL Band to analyze.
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
    return {"rows": d.RasterYSize, "columns": d.RasterXSize}


def get_bounding_box_from_raster_file_coords(
    dataset: gdal.Dataset, data_only: bool = False, band_index: int | None = None
) -> dict:
    """Get the bounding box of a GDAL dataset in its given coordinate system.

    Args:
        dataset (gdal.Dataset): GDAL dataset object.
        data_only (bool): If True, compute the bounding box of valid (non-NaN/NoData) pixels only. If False, use the full extent of the dataset. Default is False.
        band_index (int): The band index to consider for data-only bounding box calculation. Ignored if data_only is False.

    Returns:
        dict: A dictionary with keys 'minx', 'miny', 'maxx', 'maxy'.

    Raises:
        ValueError: If data_only is True and band_index is not provided.
    """
    if data_only and band_index is None:
        raise ValueError("band_index must be provided when data_only is True.")

    gt = dataset.GetGeoTransform()
    cols, rows = dataset.RasterXSize, dataset.RasterYSize

    def pixel_to_map(px: int, py: int):
        x = gt[0] + px * gt[1] + py * gt[2]
        y = gt[3] + px * gt[4] + py * gt[5]
        return x, y

    if not data_only:
        corners = [
            pixel_to_map(0, 0),
            pixel_to_map(cols, 0),
            pixel_to_map(0, rows),
            pixel_to_map(cols, rows),
        ]
    else:
        band = dataset.GetRasterBand(band_index)
        arr = band.ReadAsArray()
        nodata = band.GetNoDataValue()
        mask = ~np.isnan(arr) if nodata is None else arr != nodata
        ys, xs = np.where(mask)
        if xs.size == 0 or ys.size == 0:
            raise ValueError("No valid data found in raster.")
        corners = [
            pixel_to_map(int(xs.min()), int(ys.min())),
            pixel_to_map(int(xs.max()), int(ys.min())),
            pixel_to_map(int(xs.min()), int(ys.max())),
            pixel_to_map(int(xs.max()), int(ys.max())),
        ]

    xs, ys = zip(*corners, strict=True)
    return {"minx": min(xs), "maxx": max(xs), "miny": min(ys), "maxy": max(ys)}


def transform_raster_coords_to_wgs84(dataset: gdal.Dataset, coords: dict[str, float]) -> dict[str, float]:
    """Transform raster coordinates to WGS 84.

    Args:
        dataset (gdal.Dataset): GDAL dataset object.
        coords (dict): Dictionary with keys 'minx', 'miny', 'maxx', 'maxy' representing coordinates in the dataset's native CRS.

    Returns:
        dict: A dictionary with transformed coordinates in WGS 84 with keys 'minx', 'miny', 'maxx', 'maxy'.
    """
    try:
        transform = get_coord_transformation_to_wgs84(dataset)
    except RuntimeError:
        return {}
    lower_left = transform.TransformPoint(coords["minx"], coords["miny"])
    upper_left = transform.TransformPoint(coords["minx"], coords["maxy"])
    lower_right = transform.TransformPoint(coords["maxx"], coords["miny"])
    upper_right = transform.TransformPoint(coords["maxx"], coords["maxy"])
    xmin = min(lower_left[0], upper_left[0], lower_right[0], upper_right[0])
    ymin = min(lower_left[1], upper_left[1], lower_right[1], upper_right[1])
    xmax = max(lower_left[0], upper_left[0], lower_right[0], upper_right[0])
    ymax = max(lower_left[1], upper_left[1], lower_right[1], upper_right[1])
    return {"minx": xmin, "miny": ymin, "maxx": xmax, "maxy": ymax}


def file_level_raster_stats(dataset: gdal.Dataset) -> dict:
    """Get top-level statistics of a GDAL dataset.

    Args:
        dataset (gdal.Dataset): GDAL dataset object.

    Returns:
        dict: Dictionary containing the number of bands, rows, columns, and projection.
    """
    width = dataset.RasterXSize
    height = dataset.RasterYSize

    # bounding box
    bounding_box_dict = get_bounding_box_from_raster_file_coords(dataset, band_index=1, data_only=False)
    wgs94_bounding_box_corners = transform_raster_coords_to_wgs84(dataset, bounding_box_dict)

    return {
        "bands": dataset.RasterCount,
        "rows": height,
        "cols": width,
        **dataset.GetMetadata(),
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
    info = None if filepath.suffix.lower() == ".mif" else vector_layer_info(filepath, layer_name)
    fields = [] if info is None else [str(field) for field in info["fields"]]
    if info is None or len(set(fields)) != len(fields):
        # MapInfo MIF needs its own reader, and fields that share a name can't be read separately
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


def get_raster_analytics(dataset: gdal.Dataset, layer_name_or_band_index: str | int) -> dict:
    """Analyzes the variables in a raster dataset.

    Args:
        dataset (gdal.Dataset): The raster dataset to analyze.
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
