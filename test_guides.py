"""The articles that the apps bring: whole, and true about the messages that they say they solve."""
import ast
import json
from pathlib import Path
import unittest

HERE = Path(__file__).parent
COMMON = ("core/reach.py", "core/several.py")


def guides(root=HERE):
    return {p.parent.name: json.loads(p.read_text(encoding="utf-8")) for p in sorted(root.glob("apps/*/guide.json"))}


def said(files):
    """Every text in these programs, as far as it is fixed."""
    return [n.value for f in files for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))) if isinstance(n, ast.Constant) and isinstance(n.value, str)]


def sources(app):
    own = sorted((HERE / "apps" / app).glob("*.py"))
    web = [HERE / "apps/web.py"] if any("apps.web" in f.read_text(encoding="utf-8") for f in own) else []
    return own + web + [HERE / f for f in COMMON]


def wrong(app, guide, texts):
    heads = [title for title, _ in guide["sections"]]
    if set(guide) - {"title", "intro", "sections", "solves"}:
        yield "has an unknown part"
    if len(set(heads)) < len(heads):
        yield "has two steps with one name"
    for text in [guide["intro"], *(line for _, lines in guide["sections"] for line in lines if isinstance(line, str))]:
        if not text.strip().endswith((".", "?")):
            yield f"has no whole sentence: {text[:60]}"
        if "on this page" in text or "\n" in text:
            yield f"says what is only true in one place: {text[:60]}"
    for _, lines in guide["sections"]:
        for command in lines:
            if not command or isinstance(command, list) and (command[0].startswith(" ") or not all(isinstance(c, str) and c for c in command)):
                yield "has an empty line or a command that begins with a space"
    for words, title in guide.get("solves", {}).items():
        if title not in heads:
            yield f"solves with a step that is not there: {title}"
        if not any(words in t for t in texts):
            yield f"solves a message that nobody gives: {words}"


class Guides(unittest.TestCase):
    def test_every_guide_is_whole_and_true(self):
        found = guides()
        self.assertGreater(len(found), 10)
        for app, guide in found.items():
            self.assertEqual(list(wrong(app, guide, said(sources(app)))), [], app)
        # A step that a form names by its number is there.
        self.assertEqual(found["authentik"]["sections"][3][0], "Create its token")

    def test_a_wrong_guide_is_noticed(self):
        good = dict(title="Connect Dome Desk", intro="It knows the telescopes.", sections=[["Create a key", ["Open the settings.", ["desk key add"]]], ["Connect it", ["Enter the key."]]], solves={"no telescope": "Create a key"})
        texts = ["This key sees no telescope."]
        self.assertEqual(list(wrong("desk", good, texts)), [])
        bad = {"a message that nobody gives": dict(good, solves={"no comet": "Create a key"}), "a step that is not there": dict(good, solves={"no telescope": "Make a key"}), "no whole sentence": dict(good, intro="It knows"),
               "only true in one place": dict(good, intro="Look on this page."), "two steps": dict(good, sections=good["sections"] * 2), "unknown part": dict(good, steps=[]),
               "begins with a space": dict(good, sections=[["Create a key", [["  desk key add"]]]]), "empty line": dict(good, sections=[["Create a key", []], ["Connect it", [[]]]])}
        for why, guide in bad.items():
            self.assertTrue(any(why in w for w in wrong("desk", guide, texts)), why)


if __name__ == "__main__":
    unittest.main()
