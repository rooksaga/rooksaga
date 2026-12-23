"""An installation updates itself only with database steps that say in their first line that they only add something.
A step without this line stops every later update, and nobody sees it until the version stays the same for hours."""
from pathlib import Path
import unittest

# These need a person. A new one is added here on purpose, with a word in the release about what to do.
BY_HAND = {"001.sql","002.sql","003.sql"}


class Steps(unittest.TestCase):
    def test_each_step_says_that_it_only_adds(self):
        silent = [f.name for f in sorted(Path(__file__).parent.glob("[0-9][0-9][0-9].sql"))
                  if f.read_text().splitlines()[0] != "-- development-additive" and f.name not in BY_HAND]
        self.assertEqual(silent,[])


if __name__ == "__main__":
    unittest.main()
