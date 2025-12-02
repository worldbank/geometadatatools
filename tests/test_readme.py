import re
import sys
from io import StringIO


def extract_code_blocks(file_path, language="python"):
    """Extract code blocks of a specific language from a markdown file.

    Args:
        file_path (str): Path to the markdown file.
        language (str): Programming language of the code blocks to extract.

    Returns:
        list: List of code blocks as strings.
    """
    with open(file_path, encoding="utf-8") as f:
        content = f.read()
    pattern = rf"```{language}(.*?)```"
    return re.findall(pattern, content, re.DOTALL)


def run_code_blocks(code_blocks):
    """Run extracted code blocks and check for print outputs.

    Args:
        code_blocks (list): List of code blocks as strings.

    Raises:
        RuntimeError: If a print statement does not produce output.
        Any other exception raised during code execution.
    """
    for block in code_blocks:
        for line in block.splitlines():
            if line.strip().startswith("print"):
                # Redirect stdout to capture print statements
                old_stdout = sys.stdout
                captured_output = StringIO()
                sys.stdout = captured_output

            exec(line)

            if line.strip().startswith("print"):
                # Restore stdout
                sys.stdout = old_stdout

                # Get the captured output
                output = captured_output.getvalue().strip()
                if not output:
                    raise RuntimeError(f"Expected print output, but none was captured from line '{line}'")


def test_readme_code_blocks():
    """Check no errors are raised when running code blocks from README.md and that print statements produce output."""
    code_blocks = extract_code_blocks("README.md")
    run_code_blocks(code_blocks)
