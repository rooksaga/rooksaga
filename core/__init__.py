"""The core: records, the gate for every value, rights, decisions and history. It needs nothing that stands beside it.

Where it asks others for something, a file here has an empty list with a comment, and api.py names who answers.
"A small core" in ARCHITECTURE.md has the rules, and test_borders.py checks them."""
from pathlib import Path

# The folder of the whole program, with the pages, the steps of the database and the model.
HERE = Path(__file__).parent.parent
