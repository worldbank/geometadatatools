import os
import warnings

import requests
import yaml


def download_geojson(url: str, save_dir: str = "tests", filename: str | None = None) -> str:
    """Download a GeoJSON file from a URL and save it to a specified directory.

    If the file already exists in the directory, the download is skipped.

    Args:
        url (str): The URL of the GeoJSON file to download.
        save_dir (str): The directory where the file should be saved. Defaults to "tests".
        filename (str|None): The name to save the file as. If None, the name is derived from the URL.

    Returns:
        str: The path to the saved GeoJSON file.
    """
    # check if save_dir/filename exists, is so skip download

    if filename is None:
        filename = url.split("/")[-1]
    if filename is not None and os.path.exists(os.path.join(save_dir, filename)):
        return os.path.join(save_dir, filename)

    if not os.path.exists(save_dir):
        os.makedirs(save_dir)
    save_path = os.path.join(save_dir, filename)
    response = requests.get(url, timeout=30, verify=False)
    response.raise_for_status()
    with open(save_path, "wb") as f:
        f.write(response.content)
    return save_path


def load_manifest(manifest_path: str = "tests/file_manifest.yaml") -> dict:
    """Load a YAML manifest file containing test file information.

    Args:
        manifest_path (str): Path to the manifest YAML file.

    Returns:
        dict: A dictionary containing the manifest data.
    """
    with open(manifest_path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def setup_test_files(manifest_path="tests/file_manifest.yaml"):
    """Ensure that all test files listed in the manifest are downloaded.

    Args:
        manifest_path (str): Path to the manifest YAML file.
    """
    manifest = load_manifest(manifest_path)

    for filename, information in manifest.items():
        url = information["url"]
        # try except so that one failed download doesn't stop the rest and block the tests
        try:
            download_geojson(url, save_dir="tests/sample_files", filename=filename)
        except Exception as e:
            warnings.warn(f"Failed to download {url}: {e}", stacklevel=2)
