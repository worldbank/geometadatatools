import os

from utils import setup_test_files

non_supported_types = [
    ".md",
    ".zip",
    ".DS_Store",
    ".shx",
    ".dbf",
    ".prj",
    ".cpg",
    ".qix",
    ".xml",
    ".txt",
    ".csv",
    ".aux",
    ".tfw",
    ".gfw",
    ".hdr",
    ".nit",
    ".dat",
    ".dir",
    ".sbn",
    ".sbx",
    "cpg",
    ".CPG",
    ".docx",
    ".doc",
    ".xlsx",
    ".xls",
    ".html",
    ".rtf",
    ".lyr",
    ".lock",
    ".shp.sgml",
    ".stx",
    ".blw",
    "log",
]


def pytest_generate_tests(metafunc):
    """
    Dynamically generate test parameters after setup.
    """
    if "filename" in metafunc.fixturenames:
        # Ensure test files are downloaded
        setup_test_files()

        # Generate the list of test files
        test_files = [
            os.path.join(root, f) if ".gdb" not in root else root
            for root, _, files in os.walk("tests/sample_files")
            for f in files
            if ".gdb" not in root
            if "." in f.split("/")[-1] and not f.endswith(tuple(non_supported_types)) and not f.startswith(".")
        ] + [root for root, _, _ in os.walk("tests/sample_files") if ".gdb" in root]

        # Parametrize the test with the generated file list
        metafunc.parametrize("filename", test_files)
