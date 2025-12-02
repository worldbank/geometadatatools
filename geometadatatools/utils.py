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


def get_coord_transformation_to_wgs84(dataset: gdal.Dataset) -> osr.SpatialReference:
    """Get the coordinate transformation from the dataset's CRS to WGS 84 (EPSG:4326).

    Args:
        dataset (gdal.Dataset): GDAL dataset object.

    Returns:
        osr.SpatialReference: Coordinate transformation to WGS 84.

    Example:
    ```python
    dataset = gdal.Open("path/to/your/raster.tif")
    transform = get_coord_transformation_to_wgs84(dataset)
    transformed_point = transform.TransformPoint(x, y)
    ```
    """
    # Get projection
    projection = dataset.GetProjection()

    # Get the spatial reference of the raster
    source_srs = osr.SpatialReference()
    source_srs.ImportFromWkt(projection)

    # Define the target spatial reference (WGS 84)
    target_srs = osr.SpatialReference()
    target_srs.ImportFromEPSG(4326)

    # Create a coordinate transformation
    return osr.CoordinateTransformation(source_srs, target_srs)
