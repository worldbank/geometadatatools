"""Write the metadata of a geospatial file to a JSON file: python -m geometadatatools FILE [-o OUTPUT]."""

import argparse
import json
import sys
from pathlib import Path

from .extract import extract_metadata


def main() -> int:
    """Run the command line tool.

    Returns:
        int: The exit code, 0 if the metadata was written.
    """
    parser = argparse.ArgumentParser(
        prog="python -m geometadatatools",
        description="Extract the metadata of a geospatial file to a JSON file for import into the Metadata Editor.",
    )
    parser.add_argument("file", type=Path, help="vector or raster file")
    parser.add_argument("-o", "--output", type=Path, help="JSON file to write (default: FILE name + .metadata.json)")
    parser.add_argument("--layer", action="append", help="layer name or band number; repeat for several (default: all)")
    parser.add_argument(
        "--no-values", action="append", metavar="COLUMN", help="don't export the category values of this column"
    )
    args = parser.parse_args()

    # Band numbers are integers, layer names are text (and may look like numbers)
    layers = args.layer
    try:
        if layers:
            from .read_and_enrich import get_file_info

            if get_file_info(args.file)["type"] == "raster":
                layers = [int(layer) for layer in layers]
        document = extract_metadata(args.file, layers=layers, categorical_deny_list=args.no_values)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1

    output = args.output or Path(f"{args.file.name}.metadata.json")
    output.write_text(json.dumps(document, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    print(f"{len(document['layers'])} layer(s) written to {output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
