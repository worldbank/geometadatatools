"""Extract the metadata of a geospatial file, per layer or as one JSON document for the Metadata Editor."""

import math
import warnings
from pathlib import Path
from typing import Any

from .read_and_enrich import get_file_info, read_and_enrich, total_bounding_box_in_wgs84

#: Identifies the JSON documents written by extract_metadata. The Metadata Editor checks both values on import.
EXPORT_FORMAT = "geospatial-metadata"
EXPORT_VERSION = 1


def _file_bounding_box(filepath: str | Path) -> dict:
    """Return {"bounding_box"} for a file, plus {"bounding_box_error"} if it could not be read."""
    try:
        return {"bounding_box": total_bounding_box_in_wgs84(filepath)}
    except Exception as e:
        return {"bounding_box": None, "bounding_box_error": f"Bounding box extraction failed: {e}"}


def _to_json_value(value: Any) -> Any:
    """Convert a value to plain JSON types: NaN and infinity become None, unknown types become text.

    Args:
        value (Any): The value to convert.

    Returns:
        Any: The value as dict, list, str, bool, int, float or None.
    """
    if isinstance(value, dict):
        return {str(key): _to_json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_to_json_value(item) for item in value]
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if hasattr(value, "item"):  # numpy scalars
        return _to_json_value(value.item())
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    return str(value)


def extract_layer_metadata(
    filepath: str | Path,
    layer_name_or_band_index: str | int | None = None,
    categorical_allow_list: list[str] | None = None,
    categorical_deny_list: list[str] | None = None,
) -> dict:
    """Extract the metadata of one layer or band, with the metadata of the file it belongs to.

    Args:
        filepath (str or Path): The path to the file.
        layer_name_or_band_index (str|int, optional): The layer or band. If None, the first one is used.
        categorical_allow_list (list of str, optional): Columns to always treat as categorical.
        categorical_deny_list (list of str, optional): Columns to never treat as categorical.

    Returns:
        dict: The result of read_and_enrich plus file_info, file_type, layers, bounding_box and, for rasters,
            raster_stats.
    """
    info = get_file_info(filepath)
    if layer_name_or_band_index is None and info["layers"]:
        layer_name_or_band_index = info["layers"][0]

    metadata = read_and_enrich(filepath, layer_name_or_band_index, categorical_allow_list, categorical_deny_list)
    metadata.update(file_info=info["file"], file_type=info["type"], layers=info["layers"])
    metadata.update(_file_bounding_box(filepath))
    if info["type"] == "raster":
        metadata["raster_stats"] = info.get("raster_stats")
    return metadata


def extract_metadata(
    filepath: str | Path,
    layers: list[str | int] | None = None,
    categorical_allow_list: list[str] | None = None,
    categorical_deny_list: list[str] | None = None,
) -> dict:
    """Extract the metadata of a file as a JSON document that can be imported into the Metadata Editor.

    The document has no data and no path, only the file name. It does include the distinct values of columns with
    up to 100 categories; use categorical_deny_list for columns whose values must not be shared.

    Args:
        filepath (str or Path): The path to the file.
        layers (list, optional): The layers or bands to extract. If None, all of them.
        categorical_allow_list (list of str, optional): Columns to always treat as categorical.
        categorical_deny_list (list of str, optional): Columns to never treat as categorical.

    Returns:
        dict: format, version, file_type, file_info, bounding_box, raster_stats (rasters) and layers.

    Raises:
        ValueError: If a requested layer does not exist, or no layer could be read.
    """
    info = get_file_info(filepath)
    unknown = [layer for layer in layers or [] if layer not in info["layers"]]
    if unknown:
        raise ValueError(f"Layers not found: {unknown}. Available layers: {info['layers']}")

    document = {
        "format": EXPORT_FORMAT,
        "version": EXPORT_VERSION,
        "file_type": info["type"],
        "file_info": info["file"],
        **_file_bounding_box(filepath),
    }
    if info["type"] == "raster":
        document["raster_stats"] = info.get("raster_stats")

    document["layers"] = []
    errors = []
    for layer in layers or info["layers"]:
        try:
            metadata = read_and_enrich(filepath, layer, categorical_allow_list, categorical_deny_list)
        except Exception as e:
            warnings.warn(f"Layer {layer!r} was skipped: {e}", RuntimeWarning, stacklevel=2)
            errors.append(f"{layer}: {e}")
            continue
        document["layers"].append({"layer_name_or_band_index": layer, **metadata})

    if not document["layers"]:
        raise ValueError(f"No layers could be read from {filepath}. {'; '.join(errors)}")
    return _to_json_value(document)
