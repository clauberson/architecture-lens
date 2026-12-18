import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from architecture_lens import (compare, graph, inventory, load_rules,
                               load_snapshot, main, render_markdown_diff)

REPO = Path(__file__).resolve().parent.parent
BASE = REPO / "examples" / "compare" / "base"
HEAD = REPO / "examples" / "compare" / "head"


def write(root, relative, text):
    path = Path(root) / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def snapshot_of(root):
    return load_snapshot(root)


class GoldenFixtureTests(unittest.TestCase):
    def result(self):
        config = load_rules(REPO / "examples" / "compare" / "rules.json")
        return compare(snapshot_of(BASE), snapshot_of(HEAD), config)

    def test_shipped_example_diff(self):
        result = self.result()
        self.assertEqual(result["status"], "changed")
        self.assertEqual(result["summary"], {
            "packages_added": 2, "packages_removed": 2,
            "edges_added": 4, "edges_removed": 3, "edges_changed": 0,
            "cycles_new": 1, "cycles_resolved": 0,
            "violations_new": 0, "violations_resolved": 1,
        })
        self.assertEqual(result["packages"], {
            "added": ["example.newname", "example.report"],
            "removed": ["example.legacy", "example.oldname"],
        })
        self.assertEqual(result["cycles"],
                         {"new": [["example.db", "example.service"]],
                          "resolved": []})
        self.assertEqual(result["rename_candidates"], [{
            "removed": "example.oldname", "added": ["example.newname"],
            "confidence": "probable",
            "basis": "identical outgoing import set",
            "imports": ["example.db.OrderRepository"],
        }])
        resolved = result["policy"]["violations"]["resolved"]
        self.assertEqual([(v["rule"], v["from"]) for v in resolved],
                         [("web-must-not-use-db", "example.web")])
        self.assertEqual(resolved[0]["sources"],
                         [{"path": "example/web/Controller.java", "line": 3}])
        kinds = {(e["from"], e["import"]): e["kind"]
                 for e in result["edges"]["added"]}
        self.assertEqual(kinds[("example.service", "example.missing.Thing")],
                         "unknown")
        self.assertEqual(kinds[("example.report", "java.util.Map")],
                         "external")

    def test_shipped_example_markdown(self):
        markdown = render_markdown_diff(self.result())
        self.assertTrue(markdown.startswith("## Architecture diff\n"))
        for fragment in ("### Packages added", "### Edges removed",
                         "### Possible package renames",
                         "`example.oldname` → `example.newname` (probable",
                         "### Cycles new", "### Violations resolved",
                         "example/web/Controller.java:3"):
            self.assertIn(fragment, markdown)

    def test_deterministic(self):
        self.assertEqual(self.result(), self.result())
        self.assertEqual(render_markdown_diff(self.result()),
                         render_markdown_diff(self.result()))


class DiffSemanticsTests(unittest.TestCase):
    def test_unchanged_tree_and_line_moves_are_not_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            base, head = Path(directory) / "base", Path(directory) / "head"
            write(base, "Web.java",
                  "package example.web;\nimport java.util.List;\n")
            # Same import, moved down by blank lines and a comment.
            write(head, "Web.java",
                  "package example.web;\n\n\n// moved\n"
                  "import java.util.List;\n")
            result = compare(snapshot_of(base), snapshot_of(head))
            self.assertEqual(result["status"], "unchanged")
            self.assertIsNone(result["policy"])
            self.assertIsNone(result["summary"]["violations_new"])
            markdown = render_markdown_diff(result)
            self.assertIn("No architecture changes detected.", markdown)
            self.assertNotIn("example.web", markdown)

    def test_edge_resolution_change_reported_once_as_changed(self):
        with tempfile.TemporaryDirectory() as directory:
            base, head = Path(directory) / "base", Path(directory) / "head"
            for root in (base, head):
                write(root, "Web.java",
                      "package example.web;\nimport example.db.Db;\n")
            write(base, "Db.java", "package example.db;\nfinal class Db { }\n")
            result = compare(snapshot_of(base), snapshot_of(head))
            self.assertEqual(result["packages"]["removed"], ["example.db"])
            self.assertEqual(result["edges"]["added"], [])
            self.assertEqual(result["edges"]["removed"], [])
            changed = result["edges"]["changed"]
            self.assertEqual(len(changed), 1)
            self.assertEqual(
                (changed[0]["base"]["kind"], changed[0]["base"]["to"]),
                ("internal", "example.db"))
            self.assertEqual(
                (changed[0]["head"]["kind"], changed[0]["head"]["to"]),
                ("unknown", None))

    def test_cycle_resolved(self):
        with tempfile.TemporaryDirectory() as directory:
            base, head = Path(directory) / "base", Path(directory) / "head"
            write(base, "A.java", "package example.a;\nimport example.b.B;\n")
            write(base, "B.java", "package example.b;\nimport example.a.A;\n")
            write(head, "A.java", "package example.a;\nimport example.b.B;\n")
            write(head, "B.java", "package example.b;\nfinal class B { }\n")
            result = compare(snapshot_of(base), snapshot_of(head))
            self.assertEqual(result["cycles"],
                             {"new": [],
                              "resolved": [["example.a", "example.b"]]})

    def test_rename_candidate_uncertain_and_not_invented(self):
        with tempfile.TemporaryDirectory() as directory:
            base, head = Path(directory) / "base", Path(directory) / "head"
            write(base, "Old.java",
                  "package example.old;\nimport java.util.List;\n")
            write(base, "Empty.java", "package example.empty;\n")
            write(head, "One.java",
                  "package example.one;\nimport java.util.List;\n")
            write(head, "Two.java",
                  "package example.two;\nimport java.util.List;\n")
            write(head, "Fresh.java", "package example.fresh;\n")
            result = compare(snapshot_of(base), snapshot_of(head))
            # Two added packages share the signature: uncertain, and the
            # empty-signature packages never become rename candidates.
            self.assertEqual(result["rename_candidates"], [{
                "removed": "example.old",
                "added": ["example.one", "example.two"],
                "confidence": "uncertain",
                "basis": "identical outgoing import set",
                "imports": ["java.util.List"],
            }])


class OfflineReportTests(unittest.TestCase):
    def test_inventory_report_marks_missing_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            report = write(directory, "base.json",
                           json.dumps(inventory(BASE)))
            result = compare(load_snapshot(report), snapshot_of(HEAD))
            removed = {(e["from"], e["import"]): e
                       for e in result["edges"]["removed"]}
            edge = removed[("example.web", "example.db.OrderRepository")]
            self.assertEqual(edge["sources"], [])
            self.assertTrue(edge["evidence_absent"])
            self.assertIn("absent", render_markdown_diff(result))

    def test_graph_report_matches_its_tree(self):
        with tempfile.TemporaryDirectory() as directory:
            report = write(directory, "base.json", json.dumps(graph(BASE)))
            result = compare(load_snapshot(report), snapshot_of(BASE))
            self.assertEqual(result["status"], "unchanged")

    def test_invalid_reports_fail_closed(self):
        valid_edge = {"from": "example.a", "to": "example.b",
                      "import": "example.b.B", "kind": "internal",
                      "source": {"path": "A.java", "line": 2}}
        reports = [
            {"schema_version": 2, "packages": []},
            {"schema_version": True, "packages": []},
            {"schema_version": 1, "packages": [], "extra": 1},
            {"schema_version": 1, "status": "pass", "violations": []},
            {"schema_version": 1, "packages": [
                {"name": "example.a", "imports": []},
                {"name": "example.a", "imports": []}]},
            {"schema_version": 1, "packages": [
                {"name": "example.a", "imports": ["not a name"]}]},
            {"schema_version": 1, "packages": [
                {"name": "example.class", "imports": []}]},
            # Graph report whose cycles do not match its edges.
            {"schema_version": 1, "packages": ["example.a", "example.b"],
             "edges": [valid_edge], "cycles": [["example.a", "example.b"]]},
            # Internal edge pointing outside the import prefix.
            {"schema_version": 1, "packages": ["example.a", "example.b"],
             "edges": [dict(valid_edge, to="example.a")], "cycles": []},
            # External edge sharing a declared root.
            {"schema_version": 1, "packages": ["example.a"],
             "edges": [{"from": "example.a", "to": None,
                        "import": "example.missing.Thing",
                        "kind": "external",
                        "source": {"path": "A.java", "line": 2}}],
             "cycles": []},
            # Source evidence escaping the tree.
            {"schema_version": 1, "packages": ["example.a", "example.b"],
             "edges": [dict(valid_edge,
                            source={"path": "../A.java", "line": 2})],
             "cycles": []},
            # Duplicate edge occurrence.
            {"schema_version": 1, "packages": ["example.a", "example.b"],
             "edges": [valid_edge, valid_edge], "cycles": []},
        ]
        with tempfile.TemporaryDirectory() as directory:
            for index, report in enumerate(reports):
                path = write(directory, "bad%d.json" % index,
                             json.dumps(report))
                with self.assertRaises(ValueError, msg="report %d" % index):
                    load_snapshot(path)
            not_json = write(directory, "bad.txt", "package example.a;")
            with self.assertRaises(ValueError):
                load_snapshot(not_json)
            with self.assertRaises(ValueError):
                load_snapshot(Path(directory) / "missing.json")


class PolicyDiffTests(unittest.TestCase):
    def test_policy_change_creates_new_violation_on_same_tree(self):
        base_config = {"default": "allow", "rules": [
            {"id": "web-may-use-service", "effect": "allow",
             "from": "example.web", "to": "example.service"}]}
        head_config = {"default": "deny", "rules": [
            {"id": "web-may-use-service", "effect": "allow",
             "from": "example.web", "to": "example.service"},
            {"id": "web-must-not-use-db", "effect": "deny",
             "from": "example.web", "to": "example.db"}]}
        snapshot = snapshot_of(BASE)
        result = compare(snapshot, snapshot, base_config, head_config)
        policy = result["policy"]
        self.assertEqual(policy["default"],
                         {"base": "allow", "head": "deny", "changed": True})
        self.assertEqual([r["id"] for r in policy["rules_added"]],
                         ["web-must-not-use-db"])
        self.assertEqual(policy["rules_removed"], [])
        new = {(v["rule"], v["from"], v["import"])
               for v in policy["violations"]["new"]}
        self.assertIn(("web-must-not-use-db", "example.web",
                       "example.db.OrderRepository"), new)
        self.assertEqual(result["status"], "changed")
        self.assertIn("### Policy changes", render_markdown_diff(result))

    def test_rule_changed_by_id(self):
        rule = {"id": "r", "effect": "allow",
                "from": "example.web", "to": "example.db"}
        snapshot = snapshot_of(BASE)
        result = compare(snapshot, snapshot,
                         {"default": "allow", "rules": [rule]},
                         {"default": "allow",
                          "rules": [dict(rule, effect="deny")]})
        self.assertEqual(
            [c["id"] for c in result["policy"]["rules_changed"]], ["r"])


class CompareCliTests(unittest.TestCase):
    def run_cli(self, argv):
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), \
                contextlib.redirect_stderr(stderr):
            try:
                code = main(argv)
            except SystemExit as exit_error:
                code = exit_error.code
        return code, stdout.getvalue(), stderr.getvalue()

    def test_compare_exit_codes(self):
        rules = str(REPO / "examples" / "compare" / "rules.json")
        code, out, _ = self.run_cli(
            [str(HEAD), "--compare", str(BASE), "--rules", rules])
        self.assertEqual(code, 0)  # changes reported, not a failure
        self.assertEqual(json.loads(out)["status"], "changed")

        code, out, _ = self.run_cli(
            [str(HEAD), "--compare", str(BASE), "--format", "markdown"])
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("## Architecture diff\n"))

        code, _out, _ = self.run_cli(
            [str(HEAD), "--compare", str(BASE), "--fail-on-new-cycles"])
        self.assertEqual(code, 1)

        code, _out, _ = self.run_cli(
            [str(BASE), "--compare", str(BASE), "--fail-on-new-cycles"])
        self.assertEqual(code, 0)

        # Reversed sides: the web -> db violation is new again.
        code, _out, _ = self.run_cli(
            [str(BASE), "--compare", str(HEAD), "--rules", rules,
             "--fail-on-new-violations"])
        self.assertEqual(code, 1)

    def test_invalid_flag_combinations_exit_2(self):
        rules = str(REPO / "examples" / "compare" / "rules.json")
        cases = [
            [str(HEAD), "--format", "markdown"],
            [str(HEAD), "--compare", str(BASE), "--base-rules", rules],
            [str(HEAD), "--compare", str(BASE), "--rules", rules,
             "--base-rules", rules, "--head-rules", rules],
            [str(HEAD), "--compare", str(BASE),
             "--fail-on-new-violations"],
            [str(HEAD), "--compare", str(BASE), "--graph", "json"],
            [str(HEAD), "--compare", str(BASE), "--fail-on-cycles"],
            [str(HEAD), "--fail-on-new-cycles"],
            [str(HEAD), "--compare", str(REPO / "missing")],
        ]
        for argv in cases:
            code, _out, _err = self.run_cli(argv)
            self.assertEqual(code, 2, argv)


if __name__ == "__main__":
    unittest.main()
