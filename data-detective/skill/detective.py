# /// script
# requires-python = ">=3.12,<3.15"
# dependencies = ["duckdb==2.0.1", "numpy==2.5.5", "scipy==1.18.1", "openpyxl==3.1.5"]
#
# [tool.uv]
# python-preference = "system"
# ///
"""Data Detective: from messy files to findings one can defend. Start with: detective.py --help

The Python that is installed is taken first: Windows may refuse to start the one uv downloads, because it isn't signed.
"""
import sys

sys.dont_write_bytecode = True  # MnM stops a mod whose folder changes, and __pycache__ is a change
from lib.main import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
