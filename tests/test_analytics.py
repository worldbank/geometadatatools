import geopandas as gpd
import pytest

from geometadatatools.analytics import (
    _is_categorical,
    _summarize_column,
    band_stats,
    file_level_raster_stats,
    get_file_analytics,
    get_file_size,
    get_gdf_analytics,
    get_raster_analytics,
    layer_stats,
)
from geometadatatools.read_datafile import open_raster


def test_is_categorical():
    gdf = gpd.GeoDataFrame({"col": [1, 2, 2, 3, 3, 3]})
    assert _is_categorical(gdf, "col") is True

    gdf = gpd.GeoDataFrame({"col": list(range(101))})
    assert _is_categorical(gdf, "col") is False

    gdf = gpd.GeoDataFrame({"col": [None, None, None]})
    assert _is_categorical(gdf, "col") is False

    gdf = gpd.GeoDataFrame({"col": ["a", "b", "b", "c", "c", "c"]})
    assert _is_categorical(gdf, "col") is True


def test_summarize_column():
    gdf = gpd.GeoDataFrame({"col": [1, 2, 2, 3, 3, 3]})
    result = _summarize_column(gdf, "col", [], [])
    assert "valid" in result
    assert result["valid"] == 6
    assert "frequencies" in result

    gdf = gpd.GeoDataFrame({"col": [None, None, None]})
    result = _summarize_column(gdf, "col", [], [])
    assert result["valid"] == 0

    gdf = gpd.GeoDataFrame({"col": [1.1, 2.2, 3.3]})
    result = _summarize_column(gdf, "col", [], [])
    assert "summary_statistics" in result
    assert result["summary_statistics"]["mean"] == pytest.approx(2.2)


def test_band_stats():
    dataset = open_raster("tests/sample_files/small_tiff_sample.tif")
    result = band_stats(dataset, 1)
    assert "summary_statistics" in result


def test_get_file_size():
    filepath = "tests/sample_files/city_of_york_allotments.geojson"
    result = get_file_size(filepath)
    assert "size" in result
    assert "unit" in result

    with pytest.raises(FileNotFoundError):
        get_file_size("non_existent_file.geojson")


def test_get_file_analytics():
    filepath = "tests/sample_files/city_of_york_allotments.geojson"
    result = get_file_analytics(filepath)
    assert "file_size" in result
    assert "file_name" in result

    with pytest.raises(FileNotFoundError):
        get_file_analytics("non_existent_file.geojson")


def test_layer_stats():
    gdf = gpd.read_file("tests/sample_files/city_of_york_allotments.geojson")
    result = layer_stats(gdf, "vector")
    assert "rows" in result
    assert "columns" in result

    dataset = open_raster("tests/sample_files/small_tiff_sample.tif")
    result = layer_stats(dataset, "raster")
    assert "rows" in result
    assert "columns" in result

    with pytest.raises(AssertionError):
        layer_stats(gdf, "invalid_type")


def test_file_level_raster_stats():
    dataset = open_raster("tests/sample_files/small_tiff_sample.tif")
    result = file_level_raster_stats(dataset)
    assert "bands" in result
    assert "rows" in result

    with pytest.raises(AttributeError):
        file_level_raster_stats(None)


def test_get_gdf_analytics():
    gdf = gpd.read_file("tests/sample_files/city_of_york_allotments.geojson")
    result = get_gdf_analytics(gdf, [], [])
    assert "layer" in result
    assert "feature_types" in result

    empty_gdf = gpd.GeoDataFrame()
    result = get_gdf_analytics(empty_gdf, [], [])
    assert result["layer"]["rows"] == 0


def test_get_raster_analytics():
    dataset = open_raster("tests/sample_files/small_tiff_sample.tif")
    result = get_raster_analytics(dataset, 1)
    assert "feature_statistics" in result

    with pytest.raises(AttributeError):
        get_raster_analytics(None, 1)
