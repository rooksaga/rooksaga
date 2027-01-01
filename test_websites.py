import unittest
from core.websites import candidates, host


def row(source, name, **fields):
    return dict(source=source, name=name, fields=fields, ref=name)


class WebsiteTests(unittest.TestCase):
    def test_shared_backend_is_not_an_identity(self):
        rows = [row("routes", "club", domains="Sky.invalid., news.invalid", backend="gate.invalid", port=443),
                row("records", "gate.invalid", type="CNAME", value="camera.invalid"),
                row("records", "camera.invalid", type="A", value="192.0.2.1"),
                row("hosts", "Lens", address="192.0.2.1"), row("hosts", "Tripod", address="192.0.2.1")]
        sites = candidates(rows)
        self.assertEqual([s["name"] for s in sites[:2]], ["news.invalid", "sky.invalid"])
        self.assertEqual(len(sites), 4)
        path = sites[0]["routes"][0]
        self.assertEqual((path["port"], path["count"], len(path["via"])), (443, 2, 2))
        self.assertTrue(all(m["linked"] is None for m in path["matches"]))

    def test_ambiguous_dns_and_cycle(self):
        rows = [row("routes", "club", domains="club.invalid", backend="one.invalid"),
                row("records", "one.invalid", type="CNAME", value="two.invalid"),
                row("records", "two.invalid", type="CNAME", value="one.invalid")]
        self.assertIn("loop", candidates(rows)[0]["routes"][0]["warning"])
        rows.append(row("records", "one.invalid", type="A", value="192.0.2.3"))
        self.assertIn("Multiple", candidates(rows)[0]["routes"][0]["warning"])

    def test_normalization_and_missing_data(self):
        self.assertEqual(host("Måne.invalid."), "xn--mne-ula.invalid")
        self.assertEqual(host("2001:db8:0::1"), "2001:db8::1")
        self.assertEqual(candidates([row("routes", "club", domains=None)]), [])
        self.assertFalse(host("https://example.invalid/path"))
        self.assertFalse(host("*.invalid"))
        self.assertEqual(candidates([row("routes", "club", domains="club.invalid")])[0]["routes"][0]["count"], 0)

    def test_only_unchanged_reviewed_links_can_open_inventory(self):
        route = row("routes", "club", domains="club.invalid", backend="192.0.2.2")
        monitor = row("hosts", "Lens", address="192.0.2.2")
        monitor.update(linked="camera", unchanged=False)
        def result():
            return candidates([route, monitor])[0]["routes"][0]["matches"][0]["linked"]
        self.assertIsNone(result())
        monitor["unchanged"] = True
        self.assertEqual(result(), "camera")
