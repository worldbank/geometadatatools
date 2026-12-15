"""Tests for WGS 84 extents, reading in batches, and the metadata export."""

import json
from pathlib import Path

import geopandas as gpd
import numpy as np
import pygeohash
import pytest
import rasterio
from rasterio.transform import from_origin
from shapely.geometry import Point

from geometadatatools import extract_metadata, get_images, read_and_enrich, total_bounding_box_in_wgs84
from geometadatatools.read_datafile import iter_attribute_batches


def write_raster(path, crs, transform):
    with rasterio.open(
        path, "w", driver="GTiff", width=10, height=10, count=1, dtype="uint8", crs=crs, transform=transform
    ) as dataset:
        dataset.write(np.arange(100, dtype="uint8").reshape(10, 10), 1)
    return str(path)


@pytest.fixture
def utm_raster(tmp_path):
    # EPSG:32736: central meridian 33 E, southern hemisphere
    return write_raster(tmp_path / "utm.tif", "EPSG:32736", from_origin(500000, 7000000, 1000, 1000))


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


def test_extent_across_the_180_degree_meridian(tmp_path):
    # EPSG:3832: Pacific, central meridian 150 E; this area is Fiji
    path = write_raster(tmp_path / "fiji.tif", "EPSG:3832", from_origin(2900000, -1700000, 60000, 60000))
    element = total_bounding_box_in_wgs84(path)
    box = element["geographicBoundingBox"]
    assert box["westBoundLongitude"] == pytest.approx(176.05, abs=0.01)
    assert box["eastBoundLongitude"] == pytest.approx(-178.56, abs=0.01)
    assert pygeohash.decode(element["geohash"]).longitude == pytest.approx(178.75, abs=0.01)


def test_raster_is_left_as_it_was(utm_raster):
    statistics = read_and_enrich(utm_raster, 1)["analytics"]["feature_statistics"]["summary_statistics"]
    assert statistics["max"] == 99
    get_images(utm_raster)
    assert [path.name for path in Path(utm_raster).parent.iterdir()] == ["utm.tif"]

    with pytest.raises(ValueError, match="Band 2 does not exist"):
        read_and_enrich(utm_raster, 2)


def test_band_without_valid_pixels_has_no_statistics(utm_raster):
    with rasterio.open(utm_raster, "r+") as dataset:
        dataset.nodata = 0
        dataset.write(np.zeros((1, 10, 10), dtype="uint8"))
    with pytest.warns(UserWarning, match="Failed to get statistics"):
        statistics = read_and_enrich(utm_raster, 1)["analytics"]["feature_statistics"]["summary_statistics"]
    assert set(statistics.values()) == {None}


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
