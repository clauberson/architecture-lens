import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from architecture_lens import graph, main, render_mermaid

REPO = Path(__file__).resolve().parent.parent


def write(root, relative, text):
    path = Path(root) / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def kinds(result):
    return {edge["import"]: (edge["kind"], edge["to"])
            for edge in result["edges"]}


class GoldenFixtureTests(unittest.TestCase):
    def test_shipped_example_graph_json(self):
        self.assertEqual(graph(REPO / "examples" / "graph"), {
            "schema_version": 1,
            "packages": ["example.a", "example.b", "example.c"],
            "edges": [
                {"from": "example.a", "to": "example.b",
                 "import": "example.b.B", "kind": "internal",
                 "source": {"path": "example/a/A.java", "line": 2}},
                {"from": "example.b", "to": "example.a",
                 "import": "example.a.A", "kind": "internal",
                 "source": {"path": "example/b/B.java", "line": 2}},
                {"from": "example.c", "to": "example.a",
                 "import": "example.a.A", "kind": "internal",
                 "source": {"path": "example/c/C.java", "line": 2}},
                {"from": "example.c", "to": None,
                 "import": "example.missing.Thing", "kind": "unknown",
                 "source": {"path": "example/c/C.java", "line": 3}},
                {"from": "example.c", "to": None,
                 "import": "java.util.List", "kind": "external",
                 "source": {"path": "example/c/C.java", "line": 4}},
            ],
            "cycles": [["example.a", "example.b"]],
        })

    def test_shipped_example_graph_mermaid(self):
        self.assertEqual(
            render_mermaid(graph(REPO / "examples" / "graph")),
            "flowchart LR\n"
            '    n0["example.a"]\n'
            '    n1["example.b"]\n'
            '    n2["example.c"]\n'
            "    n0 --> n1\n"
            "    n1 --> n0\n"
            "    n2 --> n0\n"
            "    classDef cycle fill:#f8d7da,stroke:#842029;\n"
            "    class n0,n1 cycle;\n")


class ResolutionTests(unittest.TestCase):
    def test_most_specific_known_package_wins(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write(root, "Db.java", "package example.db;\nfinal class Db { }\n")
            write(root, "Report.java",
                  "package example.db.readonly;\nfinal class Report { }\n")
            write(root, "Web.java",
                  "package example.web;\n"
                  "import example.db.readonly.Report;\n"
                  "import example.db.Db;\n")
            self.assertEqual(kinds(graph(root)), {
                "example.db.readonly.Report": ("internal", "example.db.readonly"),
                "example.db.Db": ("internal", "example.db"),
            })

    def test_wildcard_and_static_resolve_to_package(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write(root, "Db.java", "package example.db;\nfinal class Db { }\n")
            write(root, "Web.java",
                  "package example.web;\n"
                  "import example.db.*;\n"
                  "import static example.db.Config.VALUE;\n"
                  "import static example.db.Config.*;\n")
            self.assertEqual(kinds(graph(root)), {
                "example.db.*": ("internal", "example.db"),
                "example.db.Config.VALUE": ("internal", "example.db"),
                "example.db.Config.*": ("internal", "example.db"),
            })

    def test_uncertain_resolutions_are_unknown_never_guessed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write(root, "Db.java", "package example.db;\nfinal class Db { }\n")
            write(root, "Web.java",
                  "package example.web;\n"
                  "import example.db.Outer.Inner;\n"
                  "import example.db.sub.Type;\n"
                  "import example.db.sub.*;\n"
                  "import example.missing.Thing;\n"
                  "import org.other.Lib;\n"
                  "import java.util.List;\n")
            result = graph(root)
            self.assertEqual(kinds(result), {
                # Nested type or undeclared subpackage: cannot tell.
                "example.db.Outer.Inner": ("unknown", None),
                "example.db.sub.Type": ("unknown", None),
                "example.db.sub.*": ("unknown", None),
                # Shares the example root but no declared package.
                "example.missing.Thing": ("unknown", None),
                # No shared root with any declared package.
                "org.other.Lib": ("external", None),
                "java.util.List": ("external", None),
            })
            # Unknown/external edges never enter the cycle graph.
            self.assertEqual(result["cycles"], [])

    def test_package_boundary_is_respected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write(root, "Db.java", "package example.db;\nfinal class Db { }\n")
            write(root, "Web.java",
                  "package example.web;\nimport example.dbx.Thing;\n")
            self.assertEqual(kinds(graph(root)),
                             {"example.dbx.Thing": ("unknown", None)})


class CycleTests(unittest.TestCase):
    def build(self, root, edges):
        for source, targets in edges.items():
            imports = "".join("import %s.T;\n" % target for target in targets)
            write(root, source.replace(".", "/") + ".java",
                  "package %s;\n%s" % (source, imports))

    def test_larger_scc_and_acyclic_feeder(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.build(root, {
                "example.a": ["example.b"],
                "example.b": ["example.c"],
                "example.c": ["example.a", "example.d"],
                "example.d": [],
                "example.e": ["example.a"],
            })
            self.assertEqual(graph(root)["cycles"],
                             [["example.a", "example.b", "example.c"]])

    def test_self_loop_is_a_cycle(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.build(root, {"example.a": ["example.a"]})
            self.assertEqual(graph(root)["cycles"], [["example.a"]])

    def test_acyclic_graph_has_no_cycles(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.build(root, {
                "example.web": ["example.service"],
                "example.service": ["example.db"],
                "example.db": [],
            })
            result = graph(root)
            self.assertEqual(result["cycles"], [])
            self.assertNotIn("classDef", render_mermaid(result))

    def test_two_disjoint_cycles_sorted_deterministically(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.build(root, {
                "example.z": ["example.y"],
                "example.y": ["example.z"],
                "example.b": ["example.a"],
                "example.a": ["example.b"],
            })
            first = graph(root)
            self.assertEqual(first["cycles"],
                             [["example.a", "example.b"],
                              ["example.y", "example.z"]])
            self.assertEqual(graph(root), first)
            self.assertEqual(render_mermaid(graph(root)),
                             render_mermaid(first))

    def test_empty_tree(self):
        with tempfile.TemporaryDirectory() as directory:
            result = graph(directory)
            self.assertEqual(result, {"schema_version": 1, "packages": [],
                                      "edges": [], "cycles": []})
            self.assertEqual(render_mermaid(result), "flowchart LR\n")


class GraphCliTests(unittest.TestCase):
    def run_cli(self, argv):
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), \
                contextlib.redirect_stderr(stderr):
            try:
                code = main(argv)
            except SystemExit as exit_error:
                code = exit_error.code
        return code, stdout.getvalue(), stderr.getvalue()

    def test_graph_exit_codes(self):
        fixture = str(REPO / "examples" / "graph")
        code, out, _ = self.run_cli([fixture, "--graph", "json"])
        self.assertEqual(code, 0)  # cycles reported, not a failure
        self.assertEqual(json.loads(out)["cycles"],
                         [["example.a", "example.b"]])

        code, out, _ = self.run_cli([fixture, "--graph", "mermaid"])
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("flowchart LR\n"))

        code, _out, _ = self.run_cli(
            [fixture, "--graph", "json", "--fail-on-cycles"])
        self.assertEqual(code, 1)

        code, _out, _ = self.run_cli(
            [str(REPO / "examples" / "boundary"),
             "--graph", "json", "--fail-on-cycles"])
        self.assertEqual(code, 0)

    def test_invalid_flag_combinations_exit_2(self):
        fixture = str(REPO / "examples" / "graph")
        code, _out, err = self.run_cli([fixture, "--fail-on-cycles"])
        self.assertEqual(code, 2)
        self.assertIn("--fail-on-cycles requires --graph", err)

        code, _out, err = self.run_cli(
            [fixture, "--graph", "json", "--rules",
             str(REPO / "examples" / "boundary" / "rules.json")])
        self.assertEqual(code, 2)
        self.assertIn("mutually exclusive", err)

        code, _out, _err = self.run_cli(
            [str(REPO / "missing"), "--graph", "json"])
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
