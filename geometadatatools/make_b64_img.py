import base64
from io import BytesIO

import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
import rasterio


def to_base64_image(
    gdf: gpd.GeoDataFrame | None = None, raster_data: np.ndarray | None = None, cmap: str = "viridis"
) -> str:
    """Converts a GeoDataFrame or raster data to a Base64 encoded image string.

    Args:
        gdf (GeoDataFrame): The GeoDataFrame to be plotted.
        raster_data (np.ndarray): The raster data to be plotted.
        cmap (str): The colormap to be used for the raster data. Default is 'viridis'.

    Returns:
        str: Base64 encoded string of the plot.

    Raises:
        ValueError: If neither gdf nor raster_data is provided.

    Example:
        img_string = to_base64_image(gdf)
        html_img_tag = f'<img src="data:image/png;base64,{img_string}" />'

    """
    fig, ax = plt.subplots()
    try:
        if raster_data is None and gdf is None:
            raise ValueError("Either gdf or raster_data must be provided.")

        if raster_data is not None:
            # If raster data is provided, plot it
            ax.imshow(raster_data, cmap=cmap)
        else:
            # Plot the GeoDataFrame
            if "geometry" not in gdf.columns:
                # gdf.plot(ax=ax, cmap=cmap)
                return ""
            # If none of the features has a geometry there is nothing to draw, and geopandas may fail
            if np.isfinite(gdf.total_bounds).all():
                gdf.plot(ax=ax, cmap=cmap, edgecolor="black")

        # Save the plot to a BytesIO object
        buf = BytesIO()
        plt.savefig(buf, format="png")
        buf.seek(0)

        # Convert the BytesIO object to a Base64 encoded string
        return base64.b64encode(buf.read()).decode("utf-8")
    finally:
        # Ensure the plot is closed even if an error occurs
        plt.close(fig)


def choose_colormap(metadata: dict[str, str], default_cmap="viridis") -> str:
    """Choose a colormap based on raster metadata.

    Args:
        metadata (dict): The metadata of the raster band.
        default_cmap (str): Default colormap to use if no match is found.

    Returns:
        str: The name of the chosen colormap.
    """
    # Check for specific metadata keys
    if metadata:
        if (
            "elevation" in metadata.get("description", "").lower()
            or "elevation" in metadata.get("long_name", "").lower()
        ):
            return "terrain"
        if (
            "temperature" in metadata.get("description", "").lower()
            or "temperature" in metadata.get("long_name", "").lower()
        ):
            return "coolwarm"
        if (
            "categorical" in metadata.get("description", "").lower()
            or "categories" in metadata.get("long_name", "").lower()
        ):
            return "tab10"
        if "probability" in metadata.get("description", "").lower():
            return "plasma"

    # Default colormap
    return default_cmap


def raster_to_base64_images(
    dataset: rasterio.DatasetReader,
    layer_name_or_band_index: None | str | int = None,
    max_pixels: int = 100_000,
) -> list[str]:
    """Convert raster bands to base64 images.

    Downsamples automatically so previews won't load the full-resolution raster into memory.

    Args:
        dataset (rasterio.DatasetReader): The open raster dataset.
        layer_name_or_band_index (None|str|int): Layer name or band index to read from the dataset.
            If None, all bands will be processed.
        max_pixels (int): maximum number of pixels to decode per preview (default 100_000).

    Returns:
        list[str]: List of base64 encoded images (downsampled).
    """
    imgs: list[str] = []

    def compute_buf(x: int, y: int, max_pix: int) -> tuple[int, int]:
        total = x * y
        if total <= max_pix:
            return x, y
        scale = (max_pix / total) ** 0.5
        return max(1, int(x * scale)), max(1, int(y * scale))

    def read_band_preview(band_index: int) -> np.ndarray:
        buf_x, buf_y = compute_buf(dataset.width, dataset.height, max_pixels)
        try:
            arr = dataset.read(band_index, out_shape=(buf_y, buf_x))
        except Exception as e:
            print(f"⚠️ Raster read error: {e}. Returning empty array.")
            return np.zeros((1, 1), dtype=np.uint8)
        try:
            m = dataset.read_masks(band_index, out_shape=(buf_y, buf_x))
            arr = np.where(m == 0, np.nan, arr)
        except Exception:
            pass
        return arr

    def normalize_for_display(arr: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        if arr is None:
            return np.zeros((1, 1), dtype=np.uint8), np.zeros((1, 1), dtype=bool)
        a = np.array(arr, dtype=np.float64)
        mask = np.isnan(a)
        valid = ~mask
        if not np.any(valid):
            return np.zeros(a.shape, dtype=np.uint8), mask
        vmin = float(np.nanmin(a))
        vmax = float(np.nanmax(a))
        norm = np.zeros_like(a, dtype=np.float64)
        if vmin != vmax:
            norm = (a - vmin) / (vmax - vmin)
        norm = np.nan_to_num(norm, nan=0.0)
        return (np.clip(norm, 0.0, 1.0) * 255).astype(np.uint8), mask

    def make_img_from_array(arr: np.ndarray, cmap: str | None = "viridis", textless: bool = False) -> str:
        """Renders an array to base64.

        If textless=True, all matplotlib text elements (axes, ticks, labels, titles) are disabled.

        Args:
            arr (np.ndarray): The array to render.
            cmap (str|None): The colormap to use.
            textless (bool): Whether to remove all text elements from the plot.

        Returns:
            str: Base64 encoded image string.
        """
        norm8, mask = normalize_for_display(arr if arr.ndim == 2 else arr[0])
        cmap_fn = plt.get_cmap(cmap or "viridis")
        rgba = cmap_fn(norm8 / 255.0)
        rgba8 = (rgba * 255).astype(np.uint8)
        rgba8[mask, 3] = 0

        # Create figure explicitly so we can strip text safely
        fig, ax = plt.subplots(figsize=(6, 6), dpi=100)
        ax.imshow(rgba8)
        if textless:
            # Strip all text elements and decorations
            ax.set_xticks([])
            ax.set_yticks([])
            ax.set_xlabel("")
            ax.set_ylabel("")
            ax.set_title("")
            for spine in ax.spines.values():
                spine.set_visible(False)

        # Convert to base64
        import base64
        from io import BytesIO

        buf = BytesIO()
        plt.savefig(buf, format="png", bbox_inches="tight", pad_inches=0.1, transparent=True)
        plt.close(fig)
        return base64.b64encode(buf.getvalue()).decode("ascii")

    def safe_make_img(arr: np.ndarray, cmap: str | None) -> list[str]:
        """Try to render image normally; fallback with text removed.

        Args:
            arr (np.ndarray): The array to render.
            cmap (str|None): The colormap to use.

        Returns:
            str: Base64 encoded image string.

        Raises:
            RuntimeError: If rendering fails both with and without text.

        """
        try:
            return make_img_from_array(arr, cmap, textless=False)
        except Exception:
            # print(f"Rendering failed ({e}). Retrying without text...")
            try:
                return make_img_from_array(arr, cmap, textless=True)
            except Exception as e2:
                raise RuntimeError(f"Rendering images failed both with and without text: {e2}") from e2

    band_indexes = dataset.indexes if layer_name_or_band_index is None else [layer_name_or_band_index]
    for band_index in band_indexes:
        imgs.append(safe_make_img(read_band_preview(band_index), choose_colormap(dataset.tags(band_index))))

    return imgs
