import math
import warnings

import geopandas as gpd
import numpy as np
import pygeohash
import rasterio
from rasterio.errors import RasterioError
from rasterio.warp import transform_bounds
from shapely.geometry import box

from .read_datafile import list_vector_layers, open_raster, vector_layer_info
from .utils import catch_exceptions_as_warnings


def geohash_calculator(bounding_box: dict[str, float]) -> str:
    """Generate a geohash for a given bounding box.

    Args:
        bounding_box (dict): A dictionary containing the bounding box coordinates with keys 'xmin', 'ymin', 'xmax', 'ymax'.

    Returns:
        str: The geohash for the bounding box.

    """
    centroid_lat = (bounding_box["ymin"] + bounding_box["ymax"]) / 2
    centroid_lon = (bounding_box["xmin"] + bounding_box["xmax"]) / 2
    if bounding_box["xmin"] > bounding_box["xmax"]:  # the box crosses the 180 degree meridian
        centroid_lon += 180 if centroid_lon <= 0 else -180
    return pygeohash.encode(centroid_lat, centroid_lon)


def file_level_vector_bounding_box_in_wgs84(file_path: str) -> dict:
    """Get the bounding box for a whole vector file, ensuring it encompasses all layers.

    Args:
        file_path (str): Path to the vector file.

    Returns:
        dict: A dictionary containing the bounding box in WGS 84 with keys 'xmin', 'ymin', 'xmax', 'ymax'.
    """
    # Initialize variables to store the overall bounding box
    overall_bounds = None

    layers = list_vector_layers(file_path)
    if not layers:
        return {}

    for layer in layers:
        # The extent comes from a scan of the layer; the features are not loaded into memory
        info = vector_layer_info(file_path, layer)
        layer_bounds = vector_bounds_in_wgs84(info["total_bounds"], info["crs"])
        if len(layer_bounds) == 0:
            continue

        # Update the overall bounding box
        if overall_bounds is None:
            overall_bounds = layer_bounds
        else:
            overall_bounds = {
                "xmin": min(overall_bounds["xmin"], layer_bounds["xmin"]),
                "ymin": min(overall_bounds["ymin"], layer_bounds["ymin"]),
                "xmax": max(overall_bounds["xmax"], layer_bounds["xmax"]),
                "ymax": max(overall_bounds["ymax"], layer_bounds["ymax"]),
            }

    if overall_bounds is None:
        return {}
    return overall_bounds


def get_bounding_box_from_raster_file_coords(
    dataset: rasterio.DatasetReader, data_only: bool = False, band_index: int | None = None
) -> dict:
    """Get the bounding box of a raster dataset in its given coordinate system.

    Args:
        dataset (rasterio.DatasetReader): The open raster dataset.
        data_only (bool): If True, compute the bounding box of valid (non-NaN/NoData) pixels only. If False, use the full extent of the dataset. Default is False.
        band_index (int): The band index to consider for data-only bounding box calculation. Ignored if data_only is False.

    Returns:
        dict: A dictionary with keys 'minx', 'miny', 'maxx', 'maxy'.

    Raises:
        ValueError: If data_only is True and band_index is not provided.
    """
    if data_only and band_index is None:
        raise ValueError("band_index must be provided when data_only is True.")

    gt = dataset.transform
    cols, rows = dataset.width, dataset.height

    def pixel_to_map(px: int, py: int):
        return gt.c + px * gt.a + py * gt.b, gt.f + px * gt.d + py * gt.e

    if not data_only:
        corners = [
            pixel_to_map(0, 0),
            pixel_to_map(cols, 0),
            pixel_to_map(0, rows),
            pixel_to_map(cols, rows),
        ]
    else:
        arr = dataset.read(band_index)
        nodata = dataset.nodatavals[band_index - 1]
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


def transform_raster_coords_to_wgs84(dataset: rasterio.DatasetReader, coords: dict[str, float]) -> dict[str, float]:
    """Transform raster coordinates to WGS 84.

    If the area crosses the 180 degree meridian, minx (west) is greater than maxx (east).

    Args:
        dataset (rasterio.DatasetReader): The open raster dataset.
        coords (dict): Dictionary with keys 'minx', 'miny', 'maxx', 'maxy' representing coordinates in the dataset's native CRS.

    Returns:
        dict: A dictionary with transformed coordinates in WGS 84 with keys 'minx', 'miny', 'maxx', 'maxy'. Empty if the
            dataset has no CRS, or its CRS can't be converted to WGS 84.
    """
    if not dataset.crs:
        return {}
    try:
        bounds = transform_bounds(
            dataset.crs, "EPSG:4326", coords["minx"], coords["miny"], coords["maxx"], coords["maxy"]
        )
    except RasterioError:
        return {}
    if not all(math.isfinite(value) for value in bounds):
        return {}
    return dict(zip(["minx", "miny", "maxx", "maxy"], bounds, strict=True))


def file_level_raster_bounding_box_in_wgs84(raster_file: str) -> dict:
    """Get the bounding box of a raster file projected into WGS 84 (EPSG:4326).

    Args:
        raster_file (str): Path to the raster file.

    Returns:
        dict: A dictionary containing the bounding box in WGS 84 with keys 'xmin', 'ymin', 'xmax', 'ymax'.
    """
    with open_raster(raster_file) as dataset:
        bounds = transform_raster_coords_to_wgs84(dataset, get_bounding_box_from_raster_file_coords(dataset))
    if not bounds:
        return {}
    return {"xmin": bounds["minx"], "ymin": bounds["miny"], "xmax": bounds["maxx"], "ymax": bounds["maxy"]}


def layer_level_vector_bounding_box_in_wgs84(gdf: gpd.GeoDataFrame) -> dict:
    """Project the bounding box of a GeoDataFrame to WGS 84 (EPSG:4326).

    Args:
        gdf (GeoDataFrame): The GeoDataFrame to calculate and project the bounding box for.

    Returns:
        dict: A dictionary containing the projected bounding box coordinates.
    """
    if not hasattr(gdf, "total_bounds") or gdf.total_bounds is None:
        return {}
    return vector_bounds_in_wgs84(gdf.total_bounds, gdf.crs)


def vector_bounds_in_wgs84(total_bounds, crs) -> dict:
    """Project layer bounds to WGS 84 (EPSG:4326).

    Args:
        total_bounds (sequence): xmin, ymin, xmax, ymax in the CRS of the layer, or None.
        crs (pyproj.CRS|str): The CRS of the layer.

    Returns:
        dict: Bounds with keys 'xmin', 'ymin', 'xmax', 'ymax'; empty if the layer has no extent or no CRS.
    """
    if total_bounds is None or not all(math.isfinite(value) for value in total_bounds):
        return {}
    xmin, ymin, xmax, ymax = total_bounds

    if not crs:
        warnings.warn(
            "GeoDataFrame has an invalid or null CRS. Please set a valid CRS before proceeding.",
            UserWarning,
            stacklevel=2,
        )
        return {}

    bbox = gpd.GeoDataFrame({"geometry": [box(xmin, ymin, xmax, ymax)]}, crs=crs)
    # Project to WGS 84
    bbox_wgs84 = bbox.to_crs(epsg=4326)
    projected_bounds = bbox_wgs84.total_bounds
    return {
        "xmin": float(projected_bounds[0]),
        "ymin": float(projected_bounds[1]),
        "xmax": float(projected_bounds[2]),
        "ymax": float(projected_bounds[3]),
    }


def file_level_bounding_box_in_wgs84(file_path: str, file_type: str) -> dict:
    """Get the bounding box for a whole file, ensuring it encompasses all layers.

    Args:
        file_path (str): Path to the vector file.
        file_type (str): Type of the file ('vector' or 'raster').

    Returns:
        dict: A dictionary containing the bounding box in WGS 84 with keys 'xmin', 'ymin', 'xmax', 'ymax'.

    Raises:
        ValueError: If the file type is unsupported.
    """
    if file_type == "vector":
        bounds = file_level_vector_bounding_box_in_wgs84(file_path)
    elif file_type == "raster":
        bounds = file_level_raster_bounding_box_in_wgs84(file_path)
    else:
        raise ValueError("Unsupported file type. Supported types are 'vector' and 'raster'.")
    if len(bounds) == 0:
        return {}
    return bounds_to_geoelement(bounds)


def bounds_to_geoelement(bounds: dict[str, float]) -> dict:
    """Convert bounding box coordinates to a GeographicElementItem.

    Args:
        bounds (dict): A dictionary containing the bounding box coordinates with keys 'xmin', 'ymin', 'xmax', 'ymax'.

    Returns:
        dict: A dictionary containing the GeographicElementItem.
    """
    return {
        "geographicBoundingBox": {
            "westBoundLongitude": bounds["xmin"],
            "eastBoundLongitude": bounds["xmax"],
            "southBoundLatitude": bounds["ymin"],
            "northBoundLatitude": bounds["ymax"],
        },
        "geohash": geohash_calculator(bounds),
    }


@catch_exceptions_as_warnings
def layer_level_geographic_element_in_wgs84_from_gdf(gdf: gpd.GeoDataFrame) -> dict:
    """Creates a GeographicElementItem (geographicBoundingBox and geohash) over the whole GeoDataFrame.

    Args:
        gdf (GeoDataFrame): The GeoDataFrame to create the GeographicElementItem for.

    Returns:
        dict: A dictionary containing the GeographicElementItem.

    Example:
        ```python
        gdf = gpd.read_file("path/to/your/file.geojson")
        geographic_element = make_geographic_element_gdf(gdf.geometry)
        print(geographic_element)  # {'geographicBoundingBox': {'westBoundLongitude': -180.0, 'eastBoundLongitude': 180.0, 'southBoundLatitude': -90.0, 'northBoundLatitude': 90.0}, 'geohash': 'gcpuv'}
        ```
    """
    projected_bounds = layer_level_vector_bounding_box_in_wgs84(gdf)
    if len(projected_bounds) == 0:
        return {}
    return bounds_to_geoelement(projected_bounds)


# def make_geographic_elements_for_gdf(gdf: gpd.GeoDataFrame) -> list[dict]:
#     """
#     Creates a GeographicElementItem for each geometry in the GeoDataFrame.

#     Args:
#         gdf (GeoDataFrame): The GeoDataFrame containing the geometries.

#     Returns:
#         dict: A dictionary containing the GeographicElementItems for each geometry.
#     """
#     geographic_elements = []
#     for _, row in gdf.iterrows():
#         # Create a GeographicElementItem for each geometry
#         if 'geometry' not in row:
#             geographic_elements.append({})
#         else:
#             geographic_element = make_geographic_element_item(row.geometry)
#             # Add the GeographicElementItem to the dictionary
#             geographic_elements.append(geographic_element)

#     return geographic_elements
