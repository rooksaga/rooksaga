"""One gate for attribute values, and nobody has rules of their own."""
from pathlib import Path
import re
import unittest

from core.attributes import LIST, accept, gate

HERE = Path(__file__).parent


def why(key, value):
    return " ".join(w for _,w in gate({key:value})[1])


class Gate(unittest.TestCase):
    def test_what_fits(self):
        good, refused = gate(dict(mac="02-00-00-00-00-0A, 020000.00000b",address=" dome.example.org ",vlan=20,model="Tower  4",address_range="192.0.2.7/24",template=False))
        self.assertEqual((good,refused),(dict(mac="02:00:00:00:00:0a, 02:00:00:00:00:0b",address="dome.example.org",vlan=20,model="Tower 4",address_range="192.0.2.0/24",template=False),[]))
        self.assertEqual(gate(dict(address="2001:db8::1"))[0],dict(address="2001:db8::1"))

    def test_what_does_not(self):
        for key,value,said in (("mac","02:00:00:00:00","MAC address"),("mac","none","says nothing"),("address","192.0.2.1:8080","IP address"),("address","two words","IP address"),("vlan",5000,"outside"),
                               ("vlan","20","whole number"),("memory_bytes",-1,"outside"),("template","yes","yes or no"),("model","x"*600,"too long"),("model","a\0b","cannot be shown"),("serial","To be filled by O.E.M.","says nothing"),("colour","red","model")):
            with self.subTest(key=key,value=str(value)[:20]):
                self.assertIn(said,why(key,value))

    def test_own_names_and_sources(self):
        self.assertEqual(gate(dict(colour="red"),own=True),(dict(colour="red"),[]))
        self.assertEqual(gate(dict(mac="nonsense",colour="red"),own=True)[0],dict(colour="red"))
        self.assertEqual(gate(dict(model="A",serial="1-2-3"),("model",))[0],dict(model="A"))
        self.assertEqual(accept(["model","vlan"],dict(model="",vlan=None,mac="02:00:00:00:00:01")),{})

    def test_everybody_uses_it(self):
        """A way in that checks values by itself is a mistake. Forms and types are looked up in attributes.py only."""
        for path in [*HERE.glob("*.py"),*HERE.glob("core/*.py"),*HERE.glob("apps/*/__init__.py"),*HERE.glob("features/*/__init__.py")]:
            if path.name in ("attributes.py",) or path.name.startswith(("check_","test_")):
                continue
            text = path.read_text()
            self.assertIsNone(re.search(r"\bTYPES\b|\[\"form\"\]|\[\"least\"\]",text),f"{path.name} has rules of its own. Use attributes.gate")
        for name in ("core/inventory.py","core/dots.py","noted.py","own_report.py","features/exchange/__init__.py"):
            self.assertIn("gate(",(HERE/name).read_text(),name)

    def test_every_entry_has_a_type_that_can_be_checked(self):
        self.assertEqual({r["type"] for r in LIST.values()},{"string","integer","boolean"})


if __name__ == "__main__":
    unittest.main()
