import warnings
from functools import wraps

from osgeo import gdal, osr


def catch_exceptions_as_warnings(func):
    """A decorator to catches exceptions, raise them as warnings, returning an empty dictionary if an exception occurs.

    Args:
        func (callable): The function to decorate.

    Returns:
        callable: The decorated function.
    """

    @wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except Exception as e:
            warnings.warn(
                f"Returning empty dict since function '{func.__name__}' raised: {e}", RuntimeWarning, stacklevel=2
            )
            return {}

    return wrapper


def get_coord_transformation_to_wgs84(dataset: gdal.Dataset) -> osr.CoordinateTransformation:
    """Get the coordinate transformation from the dataset's CRS to WGS 84 (EPSG:4326).

    Points go in as (x, y) and come out as (longitude, latitude). GDAL 3 otherwise follows the axis order of the
    CRS definition, which is latitude first for EPSG:4326, and the result would be swapped for projected rasters.

    Args:
        dataset (gdal.Dataset): GDAL dataset object.

    Returns:
        osr.CoordinateTransformation: Coordinate transformation to WGS 84.
    """
    source_srs = osr.SpatialReference()
    source_srs.ImportFromWkt(dataset.GetProjection())
    source_srs.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)

    target_srs = osr.SpatialReference()
    target_srs.ImportFromEPSG(4326)
    target_srs.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)

    return osr.CoordinateTransformation(source_srs, target_srs)
