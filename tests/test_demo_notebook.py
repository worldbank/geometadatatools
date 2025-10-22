import os
import subprocess


def test_demo_notebook():
    """Test that the demo.ipynb notebook runs without errors."""

    # Convert the notebook to a Python script
    subprocess.run(["jupyter", "nbconvert", "--to", "script", "demo.ipynb"], check=True)

    # Run the generated Python script
    try:
        subprocess.run(["python", "demo.py"], check=True)
    # tidy up the generated script
    finally:
        os.remove("demo.py")
