import json
from pathlib import Path

from geometadatatools import (
    get_file_info,
    get_images,
    read_and_enrich,
    total_bounding_box_in_wgs84,
)


def test_get_file_info(filename):
    """
    Test the get_file_info function with a real file or folder.

    Args:
        filename (str): The path to the file or folder to be tested.
    """
    filepath = Path(filename)
    for file in [filename, filepath]:
        file_info = get_file_info(file)
        assert "file" in file_info, "File key is missing in the file_info dictionary"
        assert "file_size" in file_info["file"], "File size key is missing in the file dictionary"
        assert "size" in file_info["file"]["file_size"], "Size key is missing in the file_size dictionary"
        assert isinstance(file_info["file"]["file_size"]["size"], (int, float)), "File size is not a number"
        assert "unit" in file_info["file"]["file_size"], "Unit key is missing in the file_size dictionary"
        assert file_info["file"]["file_size"]["unit"] in ["bytes", "KB", "MB", "GB"], "Unit is not a valid size unit"

        assert "file_name" in file_info["file"], "File name key is missing in the file dictionary"
        assert isinstance(file_info["file"]["file_name"], str), "File name is not a string"

        assert "file_extension" in file_info["file"], "File extension key is missing in the file dictionary"
        assert isinstance(file_info["file"]["file_extension"], str), "File extension is not a string"

        assert "creation_date" in file_info["file"], "Creation date key is missing in the file dictionary"
        assert isinstance(file_info["file"]["creation_date"], str), "Creation date is not a string"

        assert "modification_date" in file_info["file"], "Modification date key is missing in the file dictionary"
        assert isinstance(file_info["file"]["modification_date"], str), "Modification date is not a string"

        assert "last_access_date" in file_info["file"], "Last access date key is missing in the file dictionary"
        assert isinstance(file_info["file"]["last_access_date"], str), "Last access date is not a string"
        json.dumps(file_info)

        assert "type" in file_info, "Type key is missing in the info dictionary"
        assert file_info["type"] in ["vector", "raster"], "Type is not 'vector' or 'raster'"

        raster_file_extensions = {
            ".tif",
            ".tiff",
            ".nc",
            ".img",
            ".hdr",
            ".bil",
            ".bip",
            ".bsq",
            ".xyz",
            ".pdf",
            ".jpg",
            ".gif",
            ".adf",
            ".ovr",
        }
        if file_info["type"] == "raster":
            assert "raster_stats" in file_info, "Raster stats key is missing in the info dictionary"
            assert "bands" in file_info["raster_stats"], "Bands key is missing in the raster_stats dictionary"
            assert isinstance(file_info["raster_stats"]["bands"], int), "Bands is not an integer"
            assert (
                file_info["file"]["file_extension"].lower() in raster_file_extensions
            ), "File extension does not match raster type"
        else:
            assert (
                file_info["file"]["file_extension"].lower() not in raster_file_extensions
            ), "File extension does not match vector type"

        # check that layers are in file_info and that it is a non-empty list
        assert "layers" in file_info, "Layers key is missing in the info dictionary"
        assert isinstance(file_info["layers"], list), "Layers is not a list"
        assert len(file_info["layers"]) > 0, "Layers list is empty"

        # check that the file info can be serialized to JSON
        json.dumps(file_info)


def test_total_bounding_box(filename):
    """
    Test the total_bounding_box_in_wgs84 function with a real file.

    Args:
        filename (str): The path to the file to be tested.
    """
    filepath = Path(filename)
    for file in [filename, filepath]:
        total_bounding_box = total_bounding_box_in_wgs84(file)
        assert isinstance(total_bounding_box, dict), "Total bounding box is not a dictionary"
        if "geographicBoundingBox" in total_bounding_box:
            geographic_bounding_box = total_bounding_box["geographicBoundingBox"]
            assert (
                "westBoundLongitude" in geographic_bounding_box
            ), "westBoundLongitude key is missing in the geographic bounding box dictionary"
            assert (
                "eastBoundLongitude" in geographic_bounding_box
            ), "eastBoundLongitude key is missing in the geographic bounding box dictionary"
            assert (
                "southBoundLatitude" in geographic_bounding_box
            ), "southBoundLatitude key is missing in the geographic bounding box dictionary"
            assert (
                "northBoundLatitude" in geographic_bounding_box
            ), "northBoundLatitude key is missing in the geographic bounding box dictionary"
            assert isinstance(
                geographic_bounding_box["westBoundLongitude"], (int, float)
            ), "westBoundLongitude is not a number"
            assert isinstance(
                geographic_bounding_box["eastBoundLongitude"], (int, float)
            ), "eastBoundLongitude is not a number"
            assert isinstance(
                geographic_bounding_box["southBoundLatitude"], (int, float)
            ), "southBoundLatitude is not a number"
            assert isinstance(
                geographic_bounding_box["northBoundLatitude"], (int, float)
            ), "northBoundLatitude is not a number"

        if "geohash" in total_bounding_box:
            assert isinstance(total_bounding_box["geohash"], str), "geohash is not a string"
        json.dumps(total_bounding_box)


def test_read_and_enrich(filename):
    """
    Test the read_and_enrich function with a real file.

    Args:
        filename (str): The path to the file to be tested.
    """
    filepath = Path(filename)
    for file in [filename, filepath]:
        file_info = get_file_info(file)
        layers = file_info["layers"]
        for layer in layers:
            info = read_and_enrich(file, layer_name_or_band_index=layer)

            if file_info["type"] == "vector":
                assert info["crs"] is not None, "CRS is None"
                assert info["analytics"] is not None, "Analytics is None"
                assert info["analytics"]["layer"] is not None, "Layer analytics are None"
                assert info["analytics"]["feature_types"] is not None, "Layer analytics are None"
                assert info["analytics"]["feature_statistics"] is not None, "Feature statistics are None"
            else:
                assert info["projection"] is not None, "Projection is None"
                assert info["analytics"] is not None, "Analytics is None"
                assert info["analytics"]["feature_statistics"] is not None, "Feature statistics are None"

            # Check that the info is json serializable
            json.dumps(info)


def test_get_images(filename):
    """
    Test the get_images function with a real file.

    Args:
        filename (str): The path to the file to be tested.
    """
    filepath = Path(filename)
    for file in [filename, filepath]:
        file_info = get_file_info(file)
        layers = file_info["layers"]
        for layer in layers:
            img_strings = get_images(file, layer_name_or_band_index=layer)
            assert isinstance(img_strings, list), "Image strings is not a list"
            for img_string in img_strings:
                assert isinstance(img_string, str), "Image string is not a string"
