# /// script
# requires-python = ">=3.10"
# dependencies = ["pillow>=10", "tzdata", "jpholiday>=1.0"]
# ///
"""Run the bundled skill from the repository root."""
from pathlib import Path
import runpy

if __name__ == "__main__":
    root = Path(__file__).resolve().parent
    runpy.run_path(str(root / ".agents/skills/assign-cleaning-duties/scripts/duties.py"), run_name="__main__")
