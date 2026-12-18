import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from architecture_lens import ParseError, graph, inventory, main

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def tree(files):
    directory = tempfile.TemporaryDirectory()
    root = Path(directory.name)
    for name, content in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding="utf-8")
    return directory, root


class ExtractorTests(unittest.TestCase):
    def test_parser_fixture_ignores_fake_declarations(self):
        # Comments, javadoc, strings, char literals, text blocks and
        # annotation arguments in the fixture all contain text that
        # looks like package/import declarations; none may be reported.
        self.assertEqual(inventory(EXAMPLES / "parser")["packages"], [{
            "name": "example.parser",
            "imports": ["java.lang.Math.max", "java.util.*",
                        "java.util.List"],
        }])

    def test_multiline_declarations_report_keyword_line(self):
        edges = graph(EXAMPLES / "parser")["edges"]
        lines = {edge["import"]: edge["source"]["line"] for edge in edges}
        self.assertEqual(lines, {
            "java.util.List": 6,
            "java.lang.Math.max": 8,
            "java.util.*": 10,
        })

    def test_annotations_before_package(self):
        directory, root = tree({"package-info.java": (
            '@SuppressWarnings({"a", "import fake.X;"})\n'
            '@Outer(inner = @Inner("package fake;"))\n'
            "package example.annotated;\n")})
        with directory:
            self.assertEqual(inventory(root)["packages"], [
                {"name": "example.annotated", "imports": []}])

    def test_restricted_identifiers_are_legal_segments(self):
        directory, root = tree({"A.java": (
            "package com.record;\n"
            "import com.var.Thing;\n"
            "final class A {}\n")})
        with directory:
            self.assertEqual(inventory(root)["packages"], [
                {"name": "com.record", "imports": ["com.var.Thing"]}])

    def test_bom_and_crlf(self):
        directory, root = tree({"A.java": (
            b"\xef\xbb\xbfpackage example.crlf;\r\n"
            b"import java.util.List;\r\n"
            b"final class A {}\r\n")})
        with directory:
            edges = graph(root)["edges"]
            self.assertEqual(
                [(e["import"], e["source"]["line"]) for e in edges],
                [("java.util.List", 2)])

    def test_no_package_files_contribute_nothing(self):
        directory, root = tree({
            "A.java": "import java.util.List;\nfinal class A {}\n",
            "module-info.java": "module example.app { requires java.base; }\n",
            "Marker.java": "@interface Marker {}\n",
        })
        with directory:
            self.assertEqual(inventory(root)["packages"], [])

    def test_existing_examples_unchanged(self):
        self.assertEqual(inventory(EXAMPLES / "java")["packages"], [
            {"name": "example.app", "imports": ["java.util.List"]}])
        self.assertEqual(
            [p["name"] for p in inventory(EXAMPLES / "boundary")["packages"]],
            ["example.db", "example.service", "example.web"])
        self.assertEqual(graph(EXAMPLES / "graph")["cycles"],
                         [["example.a", "example.b"]])


class ParseFailureTests(unittest.TestCase):
    MALFORMED = {
        "unterminated block comment":
            "package a;\n/* import fake.X;\nfinal class A {}\n",
        "unterminated string":
            'package a;\nfinal class A { String s = "oops; }\n',
        "unterminated char":
            "package a;\nfinal class A { char c = 'x; }\n",
        "unterminated text block":
            'package a;\nfinal class A { String s = """\n oops\n }\n',
        "text block opening not at end of line":
            'package a;\nfinal class A { String s = """oops"""; }\n',
        "package missing semicolon":
            "package a\nimport java.util.List;\nfinal class A {}\n",
        "package keyword segment":
            "package com.class;\nfinal class A {}\n",
        "package trailing dot":
            "package com.;\nfinal class A {}\n",
        "import missing semicolon":
            "package a;\nimport java.util.List\nfinal class A {}\n",
        "import wildcard without name":
            "package a;\nimport .*;\nfinal class A {}\n",
        "import static without name":
            "package a;\nimport static ;\nfinal class A {}\n",
        "module import unsupported":
            "package a;\nimport module java.base;\nfinal class A {}\n",
        "misplaced import":
            "package a;\nfinal class A {}\nimport java.util.List;\n",
        "second package declaration":
            "package a;\npackage b;\nfinal class A {}\n",
        "unbalanced brace":
            "package a;\nfinal class A {\n",
        "mismatched bracket":
            "package a;\nfinal class A { int[] xs = new int[1); }\n",
    }

    def test_malformed_files_fail_closed_with_location(self):
        for label, source in self.MALFORMED.items():
            with self.subTest(label=label):
                directory, root = tree({"A.java": source})
                with directory:
                    with self.assertRaises(ParseError) as caught:
                        inventory(root)
                    self.assertRegex(str(caught.exception),
                                     r"^A\.java:\d+: ")

    def test_one_bad_file_poisons_the_whole_tree(self):
        directory, root = tree({
            "Good.java": "package good;\nimport java.util.List;\n"
                         "final class Good {}\n",
            "Bad.java": "package bad;\nimport java.util.Set\n"
                        "final class Bad {}\n",
        })
        with directory:
            with self.assertRaises(ParseError):
                graph(root)

    def test_cli_parse_failure_exits_2_with_evidence(self):
        directory, root = tree({
            "A.java": "package a;\nimport java.util.List\n"
                      "final class A {}\n"})
        with directory:
            for argv in ([str(root)], [str(root), "--graph", "json"]):
                stderr = io.StringIO()
                with redirect_stdout(io.StringIO()), \
                        redirect_stderr(stderr):
                    with self.assertRaises(SystemExit) as caught:
                        main(argv)
                self.assertEqual(caught.exception.code, 2)
                self.assertIn("parse failure: A.java:3:", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
