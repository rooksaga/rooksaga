"""Keeps the look in one place. DESIGN.md says why, look.css is where. What one feature alone needs stands in its page.css."""
import pathlib
import re
import unittest

HERE = pathlib.Path(__file__).parent
CSS = "\n".join(p.read_text() for p in (HERE / "look.css", *sorted(HERE.glob("features/*/page.css"))))
PAGES = [HERE / "dashboard.html", HERE / "read.html"]
SCRIPTS = [p for p in HERE.glob("*.js") if not p.name.endswith(".test.js")] + [*HERE.glob("features/*/page.js"), *HERE.glob("apps/*/page.js")]
COLOUR = re.compile(r"#(?:[0-9a-f]{3,4}|[0-9a-f]{6}|[0-9a-f]{8})\b(?![-\w])|\b(?:rgb|hsl|oklch)a?\(", re.I)


def tokens(side):
    found = {}
    for name, day, night in re.findall(r"--([\w-]+):light-dark\((#\w+),(#\w+)\)", CSS):
        found[name] = (day, night)[side]
    return found


def light(colour):
    raw = colour[1:7] if len(colour) > 4 else "".join(c * 2 for c in colour[1:4])
    parts = [int(raw[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    r, g, b = (p / 12.92 if p <= .04045 else ((p + .055) / 1.055) ** 2.4 for p in parts)
    return .2126 * r + .7152 * g + .0722 * b


def contrast(a, b):
    high, low = sorted((light(a), light(b)), reverse=True)
    return (high + .05) / (low + .05)


class Design(unittest.TestCase):
    def test_colours_have_a_name(self):
        """Only the list at the top of look.css names colours. Everything else uses the names."""
        body = CSS[CSS.index(":root[data-look"):]
        self.assertEqual(COLOUR.findall(body), [])
        for path in PAGES + SCRIPTS:
            for n, line in enumerate(path.read_text().splitlines(), 1):
                self.assertIsNone(COLOUR.search(line), f"{path.name}:{n} names a colour")

    def test_a_feature_names_no_new_look(self):
        """Its own styles use the names of look.css. They define none and touch nothing that every page has."""
        for path in HERE.glob("features/*/page.css"):
            with self.subTest(path.parent.name):
                text = re.sub(r"/\*.*?\*/", "", path.read_text(), flags=re.S)
                self.assertNotRegex(text, r"--[\w-]+:|@import|url\(|!important")
                for chosen in re.findall(r"([^{}]+)\{", re.sub(r"@media[^{]*\{", "", text)):
                    for one in chosen.split(","):
                        self.assertIn(".", one, f"“{one.strip()}” would change every page")

    def test_names_exist(self):
        known = set(re.findall(r"--([\w-]+):", CSS))
        self.assertEqual(set(re.findall(r"var\(--([\w-]+)", CSS)) - known, set())

    def test_text_can_be_read(self):
        for side, name in enumerate(("day", "night")):
            t = tokens(side)
            for ground in ("ground", "alt"):
                for text in ("ink", "soft", "act", "bad", "care"):
                    with self.subTest(name, text=text, on=ground):
                        self.assertGreaterEqual(contrast(t[text], t[ground]), 4.5)
                with self.subTest(name, line=ground):
                    self.assertGreaterEqual(contrast(t["edge"], t[ground]), 3)
                    self.assertGreaterEqual(contrast(t["line"], t[ground]), 3)
            for text, ground in (("on-act", "act"), ("ink", "pick"), ("act", "pick"), ("ink", "said")):
                with self.subTest(name, text=text, on=ground):
                    self.assertGreaterEqual(contrast(t[text], t[ground]), 4.5)

    def test_five_text_sizes(self):
        """Five, and three more for the view on the wall."""
        self.assertEqual(re.findall(r"font-size:(?!var\(--(?:small|text|lead|head|title|far|far-head|far-title)\))[^;}]*", CSS), [])
        for size in re.findall(r"--(?:small|text|lead|head|title):(?:clamp\()?(\d+)px", CSS):
            self.assertGreaterEqual(int(size), 14)

    def test_no_looks_in_pages(self):
        """Pages and scripts use classes. Only positions are worked out while the page runs."""
        for path in PAGES:
            self.assertNotRegex(path.read_text(), r"<style|\sstyle=")
        for path in SCRIPTS + PAGES:
            for line in path.read_text().splitlines():
                if ".style" in line and not re.search(r"\.style\.transform|Object\.assign\((?:box|menu)\.style", line):
                    self.fail(f"{path.name}: {line.strip()[:80]}")

    def test_one_sign_for_each_state(self):
        """sign() in look.js puts it there, and one block of look.css draws it. A page that writes a letter for it would look different."""
        for path in SCRIPTS + PAGES:
            self.assertNotRegex(path.read_text(encoding="utf-8"), "[●▲■○◆◼⬤]", path.name)
        drawn = [rule for rule in re.findall(r"([^{}]+)\{[^{}]*(?:background|clip-path|border-radius)[^{}]*\}", CSS)
                 if re.search(r"\[data-state=[^\]]+\][^,]*(?:::before|>i)", rule) and ".sign[" not in rule]
        self.assertEqual(drawn, [], "Draw it where .sign is drawn.")

    def test_no_scripts_in_tags(self):
        """A browser refuses them, because only whole files and the named lines of a page may run (policy.py)."""
        for path in PAGES + SCRIPTS:
            self.assertNotRegex(path.read_text(), r"<[a-z][^>\n]*\son[a-z]+=")

    def test_questions_are_part_of_the_page(self):
        """A browser may suppress its own questions. Then a button seems to do nothing. askFirst() in look.js asks inside the page."""
        for path in PAGES + SCRIPTS:
            for n, line in enumerate(path.read_text().splitlines(), 1):
                if re.search(r"(?<![\w.])(confirm|alert|prompt)\(",line) and "articleEditor.keep()" not in line:
                    self.fail(f"{path.name}:{n} asks with a question of the browser")

    def test_nothing_from_another_server(self):
        self.assertEqual([u for u in re.findall(r"url\(([^)]*)\)", CSS) if not u.startswith("/fonts/")], [])
        self.assertNotIn("@import", CSS)
        for path in PAGES:
            self.assertEqual(re.findall(r"<(?:script|link|img)[^>]*(?:src|href)=\"(?!/)[^\"]*", path.read_text()), [])

    def test_every_file_is_in_the_image(self):
        docker, allowed = (HERE / "Dockerfile").read_text(), (HERE / ".dockerignore").read_text().split()
        for path in PAGES:
            for name in re.findall(r"(?:src|href)=\"/([\w.-]+\.(?:js|css))\"", path.read_text()):
                self.assertIn(f" {name} ", docker, name)
                self.assertIn("!" + name, allowed, name)
        for name in re.findall(r"url\(/fonts/([\w.-]+)\)", CSS):
            self.assertTrue((HERE / "fonts" / name).exists(), name)
            self.assertIn(name, (HERE / "look.py").read_text())


if __name__ == "__main__":
    unittest.main()
