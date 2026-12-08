"""Makes ../src importable from the tests (the program is a set of plain scripts)."""
import os
import sys

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src")
if SRC not in sys.path:
    sys.path.insert(0, os.path.abspath(SRC))
