"""Regression tests for the documented source-analysis trust boundary."""
import ast
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

import architecture_lens
from architecture_lens import graph, inventory, main


def write(root, name, content):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


class TrustBoundaryTests(unittest.TestCase):
    def symlink(self, target, link):
        try:
            link.symlink_to(target, target_is_directory=target.is_dir())
        except (OSError, NotImplementedError):
            self.skipTest("symlinks are not supported on this platform")

    def test_file_count_limit_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("A.java", "B.java", "C.java"):
                write(root, name, "package example;\n")
            with patch.object(architecture_lens, "MAX_FILES", 2):
                with self.assertRaisesRegex(ValueError, "too many files"):
                    inventory(root)

    def test_file_size_limit_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write(root, "A.java",
                  "package example;\n/* " + "x" * 128 + " */\n")
            with patch.object(architecture_lens, "MAX_BYTES", 64):
                with self.assertRaisesRegex(ValueError,
                                            "source file too large"):
                    inventory(root)

    def test_limit_error_does_not_echo_input_path(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write(root, "A.java", "package example;\n")
            write(root, "B.java", "package example;\n")
            with patch.object(architecture_lens, "MAX_FILES", 1):
                stderr = io.StringIO()
                with redirect_stderr(stderr):
                    with self.assertRaises(SystemExit) as stopped:
                        main([str(root)])
            self.assertEqual(stopped.exception.code, 2)
            self.assertIn("error:", stderr.getvalue())
            self.assertNotIn(str(root), stderr.getvalue())

    def test_symlinked_file_is_skipped(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            real = write(root, "Real.java", "package example.real;\n")
            self.symlink(real, root / "Link.java")
            self.assertEqual(
                [entry["name"] for entry in inventory(root)["packages"]],
                ["example.real"],
            )

    def test_symlinked_directory_is_not_traversed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write(root, "Visible.java", "package example.visible;\n")
            with tempfile.TemporaryDirectory() as external:
                write(Path(external), "Hidden.java",
                      "package example.hidden;\n")
                self.symlink(Path(external), root / "linked")
                self.assertEqual(
                    [entry["name"] for entry in inventory(root)["packages"]],
                    ["example.visible"],
                )

    def test_generated_directories_are_excluded_everywhere(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write(root, "src/main/java/example/app/App.java",
                  "package example.app;\n")
            write(root, "target/generated-sources/annotations/example/gen/G.java",
                  "package example.gen;\n")
            write(root, "build/generated/sources/example/buildgen/B.java",
                  "package example.buildgen;\n")
            write(root, "src/generated/example/nested/N.java",
                  "package example.nested;\n")
            expected = [{"name": "example.app", "imports": []}]
            self.assertEqual(inventory(root)["packages"], expected)
            self.assertEqual(graph(root)["packages"], ["example.app"])
            # Excluded files are not counted toward the file limit.
            with patch.object(architecture_lens, "MAX_FILES", 1):
                self.assertEqual(inventory(root)["packages"], expected)

    def test_explicitly_selected_generated_root_is_scanned(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "generated"
            root.mkdir()
            write(root, "App.java", "package example.app;\n")
            self.assertEqual(
                [entry["name"] for entry in inventory(root)["packages"]],
                ["example.app"],
            )

    def test_no_source_execution_or_network_primitives(self):
        source = Path(architecture_lens.__file__).read_text(encoding="utf-8")
        tree = ast.parse(source)
        banned_modules = {
            "subprocess", "socket", "ssl", "urllib", "http", "requests",
            "importlib", "runpy", "multiprocessing", "ctypes",
        }
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split(".")[0]
                                for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        self.assertFalse(imported & banned_modules,
                         "execution/network imports present: %s"
                         % sorted(imported & banned_modules))

        name_calls, attribute_calls = set(), set()
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            if isinstance(node.func, ast.Name):
                name_calls.add(node.func.id)
            elif isinstance(node.func, ast.Attribute):
                attribute_calls.add(node.func.attr)
        self.assertFalse(name_calls & {"eval", "exec", "__import__"})
        self.assertFalse(attribute_calls & {
            "system", "popen", "spawn", "fork", "urlopen", "request",
        })

    def test_reports_do_not_expose_source_contents(self):
        secret = "SYNTHETIC_SECRET_4c1d9e"
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write(root, "App.java",
                  'package example.app;\nimport java.util.List;\n'
                  'String note = "%s";\n// password = %s\n'
                  % (secret, secret))
            for report in (json.dumps(inventory(root)),
                           json.dumps(graph(root))):
                self.assertNotIn(secret, report)


if __name__ == "__main__":
    unittest.main()
