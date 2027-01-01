"""The words on the pages and their explanations stay together.

Changed a term or what a page does? Then words.json, and the library article about it, are part of the same change."""
import json
import pathlib
import re
import unittest

HERE = pathlib.Path(__file__).parent
WORDS = json.loads((HERE / "words.json").read_text())
# A feature explains its pages in its own manifest.
for said in HERE.glob("features/*/manifest.json"):
    WORDS["pages"].update(json.loads(said.read_text()).get("pages", {}))
PAGE = (HERE / "dashboard.html").read_text()
SCRIPTS = {p.name: p.read_text() for p in HERE.glob("*.js") if not p.name.endswith(".test.js")} | {"dashboard.html": PAGE} | {str(p.relative_to(HERE)): p.read_text() for p in [*HERE.glob("features/*/page.js"), *HERE.glob("apps/*/page.js")]}
# Areas, and pages with more than one view. Each view has a title and an explanation of its own.
NO_PAGE = {"Inventory", "Map", "Knowledge", "People", "Settings", "Configuration items", "Calendar", "Words and classes", "Classes and sources", "Rules", "Backup and export"}


def names():
    menu = PAGE[PAGE.index("const AREAS="):PAGE.index("const EARLIER=")]
    kinds = re.search(r"const KINDS=\{(.*?)\}", SCRIPTS["decide.js"])[1]   # The kinds of a decision explain themselves too.
    features = {n for text in SCRIPTS.values() for n in re.findall(r"featurePages\.push\(\{[^\n]*?\bname:'([^']+)'", text)}
    return (set(re.findall(r"'([A-Z][^']*)'", menu)) - NO_PAGE) | features | {a or b for a,b in re.findall(r"(?:'([^']+)'|(\w+)):", kinds)}


def sentences():
    """Every text a person can read, with where it stands. Names inside the program have no spaces."""
    for name, text in SCRIPTS.items():
        for n, line in enumerate(text.splitlines(), 1):
            if not line.lstrip().startswith("//"):
                for said in re.findall(r"'([^'\n]*)'|\"([^\"\n]*)\"|`([^`\n]*)`", line):
                    yield f"{name}:{n}", "".join(said)
    for name in ("knowledge.json", "inventory_guide.json"):
        for said in re.findall(r'"([^"\n]*)"', (HERE / name).read_text()):
            yield name, said
    # A command is no sentence.
    for file in sorted(HERE.glob("apps/*/guide.json")):
        guide = json.loads(file.read_text())
        for said in [guide["title"], guide["intro"], *(s for title, lines in guide["sections"] for s in (title, *(l for l in lines if isinstance(l, str))))]:
            yield str(file.relative_to(HERE)), said


class Words(unittest.TestCase):
    def test_every_page_says_what_it_is_for(self):
        self.assertEqual(names() - set(WORDS["pages"]), set(), "pages without an explanation")
        self.assertEqual(set(WORDS["pages"]) - names() - {"You", "Personal access", "Connect", "One decision", "Wall", "Backups"}, set(), "explanations without a page")
        for name, page in WORDS["pages"].items():
            self.assertTrue(page["title"] and page["says"].endswith((".", "?")) and len(page["says"]) <= 200, name)

    def test_every_term_is_explained(self):
        used = set(re.findall(r"(?:headed|card)\([^;\n]*?,'([a-z]+)'[,)]", "\n".join(SCRIPTS.values())))
        self.assertGreater(len(used), 5)
        self.assertEqual(used - set(WORDS["terms"]), set(), "terms on a page without an explanation")
        for key, term in WORDS["terms"].items():
            with self.subTest(key):
                self.assertEqual(set(term), {"name", "says", "example", "also", "see"})
                self.assertTrue(20 <= len(term["says"]) <= 200 and term["says"].endswith("."))
                self.assertGreater(len(term["example"]), 20)
                self.assertEqual(set(term["see"]) - set(WORDS["terms"]), set())
                self.assertNotIn(key, term["see"])

    def test_another_name_leads_to_one_term(self):
        said = [w.casefold() for t in WORDS["terms"].values() for w in {t["name"], *t["also"]}]
        self.assertEqual({w for w in said if said.count(w) > 1}, set())

    def test_every_kind_of_connection_is_said_in_plain_words(self):
        kinds = {r["label"] for r in json.loads((HERE / "model" / "catalog.json").read_text())["relationships"].values()}
        self.assertEqual(set(WORDS["links"]), kinds)
        for kind, said in WORDS["links"].items():
            with self.subTest(kind):
                self.assertTrue({"asks", "says", "fails", "architects"} <= set(said) <= {"asks", "says", "fails", "named", "architects"})
                self.assertTrue(said["asks"].endswith("?") and len(said["asks"]) <= 40)
                for text in (v for k, v in said.items() if k != "asks"):
                    self.assertTrue("{a}" in text and "{b}" in text and text.endswith(".") and len(text) <= 120, text)

    def test_old_words_are_gone(self):
        # “All Items” is how Nginx Proxy Manager calls it.
        old = re.compile(r"(?<!onfiguration )(?<!All )\bitems?\b", re.I)
        for where, said in sentences():
            if " " in said and not re.match(r"[a-z]+ [a-z ]+$", said) and not re.search(r"item:|#item|/item", said):
                self.assertIsNone(old.search(said), f"{where} says item instead of CI: {said[:90]}")

    def test_no_words_of_one_vendor(self):
        """The usual words of the trade belong to everybody. Names of products and tables do not."""
        vendor = re.compile(r"service.?n[o]w|\bcsdm\b|cmdb_ci|service graph|service mapping|now platform|technology management", re.I)
        texts = {p.name: p.read_text() for p in [*HERE.glob("*.md"), *(HERE / "model").glob("*.md"), *HERE.glob("features/*/*.md")]}
        for name, text in (texts | {"words.json": json.dumps(WORDS), "knowledge.json": (HERE / "knowledge.json").read_text()}).items():
            self.assertIsNone(vendor.search(text), name)


if __name__ == "__main__":
    unittest.main()
