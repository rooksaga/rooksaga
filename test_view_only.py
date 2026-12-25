"""What APP_STORE.md offers people who set up Authentik with files: the account may look at applications, and nothing else."""
from pathlib import Path
import unittest


class ViewOnly(unittest.TestCase):
    def test_blueprint(self):
        page = Path(__file__).with_name("APP_STORE.md").read_text().split("## Authentik\n",1)[1].split("\n## ",1)[0]
        ready = page.split("```yaml\n",1)[1].split("```",1)[0]
        rights = ready.split("permissions:\n",1)[1].split("  - model:",1)[0].split()
        self.assertEqual(rights,["-","authentik_core.view_application"])
        self.assertIn("expiring: false",ready)
        for never in ("key:","superuser","groups:"):
            self.assertNotIn(never,ready)


if __name__ == "__main__":
    unittest.main()
