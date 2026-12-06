import tempfile
import unittest
from pathlib import Path
from architecture_lens import inventory

class InventoryTests(unittest.TestCase):
    def test_sorted_deduplicated(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "A.java").write_text("package z;\nimport java.util.List;\nimport java.util.List;\n", encoding="utf-8")
            (root / "B.java").write_text("package a;\n// import fake.X;\nimport java.util.Set;\n", encoding="utf-8")
            self.assertEqual(inventory(root)["packages"], [{"name": "a", "imports": ["java.util.Set"]}, {"name": "z", "imports": ["java.util.List"]}])

    def test_invalid_root(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                inventory(Path(directory) / "missing")

    def test_empty(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(inventory(directory)["packages"], [])
