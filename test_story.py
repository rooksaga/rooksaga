"""The check of an idea finds what is missing, and does not let itself be talked out of it."""
from pathlib import Path
import re
import unittest

from check_story import LINES, change, story

HERE = Path(__file__).parent
GOOD = """As a gardener, I want to see which lamp is on, so that nobody stumbles.

## Checked against

- Vision: fits, it answers who is affected when a lamp fails
- **Model**: changes, the attribute "brightness" is missing and comes first
- Architecture: fits, it is a live state and is not stored
- Design: fits, one line in the box Right now, no new button
- Rights: not touched, everybody who sees the lamp may see this
- Simpler: fits, the tool reports it already and it only has to be shown

## Done when

- [ ] An invented lamp that is on shows "On" with its source and time.
- [ ] A lamp that does not answer is never shown as off.
"""


class Story(unittest.TestCase):
    def test_a_checked_story(self):
        self.assertEqual(story(GOOD),([],[]))
        self.assertEqual(story(GOOD.replace("Vision: fits, it","Vision: conflicts, because it"))[1],["Vision"])
        self.assertEqual(story(GOOD.replace("\n","\r\n")),([],[]))

    def test_what_is_missing(self):
        for change_,said in (((r"- Vision: .*\n",""),"Vision has no answer"),((r"Rights: not touched.*","Rights: fits"),"Rights needs a reason"),((r"Design: fits,","Design: I think"),"Design begins with"),
                             ((r"(?s)## Checked against.*?## Done","## Done"),"“Checked against” is missing"),((r"- \[ \] A lamp.*\n",""),"at least two points"),
                             ((r"An invented lamp.*","The page is fast and works on phones"),"“fast” cannot be tested"),((r"An invented lamp.*","It works"),"too short"),
                             ((r"A lamp that does not answer is never shown as off","A lamp that is silent is shown with a question mark"),"must not happen")):
            with self.subTest(said):
                self.assertIn(said," ".join(story(re.sub(*change_,GOOD))[0]))
        self.assertTrue(story("")[0] and story(None)[0])
        self.assertTrue(story("<!--"+GOOD+"-->")[0],"hidden text does not count")

    def test_the_empty_form_does_not_pass(self):
        form = (HERE/".github/ISSUE_TEMPLATE/story.md").read_text()
        self.assertGreaterEqual(len(story(form)[0]),len(LINES))
        self.assertTrue(all(f"- {line}:" in form for line in LINES) and all(f"| {line} |" in (HERE/"IDEAS.md").read_text() for line in LINES))

    def test_a_number_makes_it_testable(self):
        self.assertEqual(story(GOOD.replace('An invented lamp that is on shows "On" with its source and time','The first answer is fast: within 0.5 seconds with 5,000 lamps'))[0],[])

    def test_a_pull_request(self):
        self.assertEqual(change("Story: #12",["look.css"],["look.css"]),[])
        self.assertEqual(change("No story, a wrong word",[],["README.md"]),[])
        self.assertTrue(change("Some text",[],[]) and change("<!-- #12 -->",[],[]))
        for added in ("046.sql","apps/lamps/__init__.py","compose.lamps.yaml"):
            with self.subTest(added):
                self.assertIn("ARCHITECTURE.md"," ".join(change("Story: #12",[added],[added])))
                self.assertEqual(change("Story: #12",[added],[added,"ARCHITECTURE.md"]),[])
                self.assertEqual(change("Story: #12\nArchitecture: the lamps are stored like every other fact, nothing else changes",[added],[added]),[])
        self.assertTrue(change("#12\nArchitecture: ok",["046.sql"],["046.sql"]))
        self.assertTrue(change("#12",[],["check_access.py"],["+OPEN = "]),"an address without sign-in is a decision")

    def test_the_documents_exist(self):
        for name in re.findall(r"\]\(([\w/.]+)\)",(HERE/"IDEAS.md").read_text()):
            self.assertTrue((HERE/name).exists(),name)
        self.assertIn("IDEAS.md",(HERE/"AGENTS.md").read_text())


if __name__ == "__main__":
    unittest.main()
