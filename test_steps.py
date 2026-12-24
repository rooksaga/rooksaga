"""An installation updates itself only with database steps that say in their first line that they only add something.
A step without this line stops every later update, and nobody sees it until the version stays the same for hours.

A step that does more is a major change. The last build before it is kept for good and named in bridges.json, so that old backups
find their way over it."""
import json
from pathlib import Path
import re
import unittest

HERE = Path(__file__).parent
# From the time before there was anything to keep.
BY_HAND = {"001.sql","002.sql","003.sql"}


def wrong(files, bridges):
    """files: name to first line. What has to be done before this can be merged."""
    said, major = [], {n for n,first in files.items() if first != "-- development-additive" and n not in BY_HAND}
    named = [b.get("step") for b in bridges]
    said += [f"{n} does more than add. Keep the last build before it and name it in bridges.json" for n in sorted(major-set(named))]
    said += [f"bridges.json names {n}, which is no major step" for n in named if n not in major]
    if len(set(named)) != len(named):
        said.append("bridges.json names a step twice")
    for b in bridges:
        if set(b) != {"step","version","image"} or not re.fullmatch(r"[0-9]+(\.[0-9]+){2}",str(b.get("version"))) or \
                not re.fullmatch(r"ghcr\.io/rooksaga/rooksaga@sha256:[0-9a-f]{64}",str(b.get("image"))):
            said.append("A kept build needs its step, its version and its image with the checksum")
    return said


class Steps(unittest.TestCase):
    def test_each_step_only_adds_or_has_a_kept_build(self):
        files = {f.name:f.read_text().splitlines()[0] for f in HERE.glob("[0-9][0-9][0-9].sql")}
        self.assertEqual(wrong(files,json.loads((HERE/"bridges.json").read_text())),[])

    def test_a_major_step_without_a_kept_build_is_refused(self):
        files = {"001.sql":"x","004.sql":"-- development-additive","005.sql":"ALTER TABLE x"}
        kept = dict(step="005.sql",version="0.0.9",image="ghcr.io/rooksaga/rooksaga@sha256:"+"a"*64)
        self.assertEqual(wrong(files,[kept]),[])
        self.assertIn("005.sql does more than add",wrong(files,[])[0])
        for bad in ([dict(kept,image="ghcr.io/rooksaga/rooksaga:latest")],[dict(kept,version="")],[kept,kept],[dict(kept,step="004.sql")]):
            self.assertTrue(wrong(files,bad))


if __name__ == "__main__":
    unittest.main()
