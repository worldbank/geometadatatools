"""Tests for WGS 84 extents, reading in batches, and the metadata export."""

import json

import geopandas as gpd
import numpy as np
import pytest
from osgeo import gdal, osr
from shapely.geometry import Point

from geometadatatools import extract_metadata, read_and_enrich, total_bounding_box_in_wgs84
from geometadatatools.read_datafile import iter_attribute_batches


@pytest.fixture
def utm_raster(tmp_path):
    path = str(tmp_path / "utm.tif")
    dataset = gdal.GetDriverByName("GTiff").Create(path, 10, 10, 1)
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(32736)  # central meridian 33 E, southern hemisphere
    dataset.SetProjection(srs.ExportToWkt())
    dataset.SetGeoTransform([500000, 1000, 0, 7000000, 0, -1000])
    dataset.GetRasterBand(1).WriteArray(np.arange(100).reshape(10, 10))
    dataset = None
    return path


@pytest.fixture
def points(tmp_path):
    path = str(tmp_path / "points.gpkg")
    gdf = gpd.GeoDataFrame(
        {
            "group": ["a", "b", None] * 10,
            "share": ["1,000"] * 30,
            "value": np.arange(30) / 7,
            "one": [1.5] + [None] * 29,
        },
        geometry=[Point(33 + i / 100, -20) for i in range(30)],
        crs=4326,
    )
    gdf.to_file(path, layer="first")
    gdf.to_file(path, layer="second")
    return path


def test_projected_raster_extent_is_longitude_latitude(utm_raster):
    box = total_bounding_box_in_wgs84(utm_raster)["geographicBoundingBox"]
    assert box["westBoundLongitude"] == pytest.approx(33.0, abs=0.01)
    assert box["northBoundLatitude"] == pytest.approx(-27.1, abs=0.1)


def test_batches_cover_all_columns(points):
    batches = list(iter_attribute_batches(points, "first", ["group", "share", "value"], rows=30, max_cells=60))
    assert [list(batch.columns) for batch in batches] == [["group", "share"], ["value"]]


def test_vector_analytics(points):
    result = read_and_enrich(points, "first")
    analytics = result["analytics"]
    assert analytics["layer"]["rows"] == 30
    assert analytics["layer"]["columns"] == 5
    assert analytics["feature_statistics"]["group"]["data_dictionary"] == ["a", "b"]
    assert analytics["feature_types"]["share"] == "int64"
    assert analytics["feature_types"]["geometry"] == "geometry"
    assert result["crs"]["id"]["code"] == 4326


def test_extract_metadata(points, utm_raster):
    document = extract_metadata(points, categorical_deny_list=["group"])
    assert [layer["layer_name_or_band_index"] for layer in document["layers"]] == ["first", "second"]
    assert "data_dictionary" not in document["layers"][0]["analytics"]["feature_statistics"]["group"]
    json.dumps(document, allow_nan=False)
    assert document["file_info"]["file_name"] == "points.gpkg"
    assert extract_metadata(utm_raster)["raster_stats"]["bands"] == 1

    with pytest.raises(ValueError, match="Layers not found"):
        extract_metadata(points, layers=["third"])
