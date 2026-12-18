import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from architecture_lens import check, load_rules, main

REPO = Path(__file__).resolve().parent.parent


def write(root, relative, text):
    path = Path(root) / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def config(rules, default="allow"):
    return {"default": default, "rules": rules}


class BoundaryRuleTests(unittest.TestCase):
    def fixture(self, directory):
        root = Path(directory)
        write(root, "web/Controller.java",
              "package example.web;\n"
              "import example.service.OrderService;\n"
              "import example.db.OrderRepository;\n")
        write(root, "service/OrderService.java",
              "package example.service;\n"
              "import example.db.OrderRepository;\n")
        return root

    def test_prohibited_dependency_reports_rule_and_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            root = self.fixture(directory)
            result = check(root, config([
                {"id": "web-must-not-use-db", "effect": "deny",
                 "from": "example.web", "to": "example.db"},
                {"id": "web-may-use-service", "effect": "allow",
                 "from": "example.web", "to": "example.service"},
                {"id": "service-may-use-db", "effect": "allow",
                 "from": "example.service", "to": "example.db"},
            ]))
            self.assertEqual(result["status"], "fail")
            self.assertEqual(result["edges_checked"], 3)
            self.assertEqual(result["violations"], [{
                "rule": "web-must-not-use-db",
                "from": "example.web",
                "import": "example.db.OrderRepository",
                "target": "example.db",
                "source": {"path": "web/Controller.java", "line": 3},
            }])

    def test_approved_edges_pass(self):
        with tempfile.TemporaryDirectory() as directory:
            root = self.fixture(directory)
            result = check(root, config([
                {"id": "web-may-use-service", "effect": "allow",
                 "from": "example.web", "to": "example.service"},
                {"id": "service-may-use-db", "effect": "allow",
                 "from": "example.service", "to": "example.db"},
            ], default="deny"))
            # Only the unapproved web -> db edge violates the allowlist.
            self.assertEqual([v["import"] for v in result["violations"]],
                             ["example.db.OrderRepository"])
            self.assertIsNone(result["violations"][0]["rule"])

    def test_narrow_allow_carves_exception_out_of_broad_deny(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write(root, "A.java",
                  "package example.web;\n"
                  "import example.db.readonly.ReportView;\n"
                  "import example.db.OrderRepository;\n")
            result = check(root, config([
                {"id": "no-db", "effect": "deny",
                 "from": "example.web", "to": "example.db"},
                {"id": "readonly-ok", "effect": "allow",
                 "from": "example.web", "to": "example.db.readonly"},
            ]))
            self.assertEqual([v["import"] for v in result["violations"]],
                             ["example.db.OrderRepository"])

    def test_deny_wins_a_specificity_tie(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write(root, "A.java",
                  "package example.web;\nimport example.db.OrderRepository;\n")
            result = check(root, config([
                {"id": "allow-db", "effect": "allow",
                 "from": "example.web", "to": "example.db"},
                {"id": "deny-db", "effect": "deny",
                 "from": "example.web", "to": "example.db"},
            ]))
            self.assertEqual(result["violations"][0]["rule"], "deny-db")

    def test_prefix_matching_respects_package_boundaries(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write(root, "A.java",
                  "package example.webhook;\n"
                  "import example.dbx.OrderRepository;\n"
                  "import example.db.*;\n"
                  "import static example.db.Config.VALUE;\n")
            result = check(root, config([
                {"id": "web-must-not-use-db", "effect": "deny",
                 "from": "example.web", "to": "example.db"},
                {"id": "webhook-must-not-use-db", "effect": "deny",
                 "from": "example.webhook", "to": "example.db"},
            ]))
            # example.dbx is a different package; the wildcard and the
            # static import both resolve to the example.db boundary.
            self.assertEqual(
                [(v["import"], v["target"]) for v in result["violations"]],
                [("example.db.*", "example.db"),
                 ("example.db.Config.VALUE", "example.db.Config")])

    def test_unmatched_edges_follow_default_allow(self):
        with tempfile.TemporaryDirectory() as directory:
            root = self.fixture(directory)
            result = check(root, config([
                {"id": "unrelated", "effect": "deny",
                 "from": "example.cli", "to": "example.db"},
            ]))
            self.assertEqual(result["status"], "pass")
            self.assertEqual(result["violations"], [])

    def test_shipped_example_fixture(self):
        rules = load_rules(REPO / "examples" / "boundary" / "rules.json")
        result = check(REPO / "examples" / "boundary", rules)
        self.assertEqual(result["edges_checked"], 3)
        self.assertEqual(len(result["violations"]), 1)
        self.assertEqual(result["violations"][0]["rule"], "web-must-not-use-db")


class LoadRulesTests(unittest.TestCase):
    def load(self, directory, payload):
        path = write(directory, "rules.json",
                     payload if isinstance(payload, str) else json.dumps(payload))
        return load_rules(path)

    def valid(self):
        return {"schema_version": 1, "rules": [
            {"id": "no-db", "effect": "deny",
             "from": "example.web", "to": "example.db"}]}

    def test_valid_file_defaults_to_allow(self):
        with tempfile.TemporaryDirectory() as directory:
            loaded = self.load(directory, self.valid())
            self.assertEqual(loaded["default"], "allow")
            self.assertEqual(loaded["rules"][0]["id"], "no-db")

    def test_missing_file_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                load_rules(Path(directory) / "missing.json")

    def test_invalid_configs_fail_closed(self):
        cases = [
            "not json",
            ["not", "an", "object"],
            {"schema_version": 2, "rules": self.valid()["rules"]},
            {"schema_version": 1, "surprise": True, "rules": self.valid()["rules"]},
            {"schema_version": 1, "default": "maybe", "rules": self.valid()["rules"]},
            {"schema_version": 1, "rules": "no-db"},
            {"schema_version": 1, "rules": []},
            {"schema_version": 1, "rules": [{"id": "x", "effect": "deny",
                                             "from": "example.web"}]},
            {"schema_version": 1, "rules": [{"id": "bad id!", "effect": "deny",
                                             "from": "example.web",
                                             "to": "example.db"}]},
            {"schema_version": 1, "rules": [{"id": "x", "effect": "audit",
                                             "from": "example.web",
                                             "to": "example.db"}]},
            {"schema_version": 1, "rules": [{"id": "x", "effect": "deny",
                                             "from": "example..web",
                                             "to": "example.db"}]},
            {"schema_version": 1, "rules": [{"id": "x", "effect": "deny",
                                             "from": "example.web",
                                             "to": "example.db.*"}]},
            {"schema_version": 1, "rules": [
                {"id": "dup", "effect": "deny",
                 "from": "example.web", "to": "example.db"},
                {"id": "dup", "effect": "allow",
                 "from": "example.web", "to": "example.service"}]},
        ]
        for payload in cases:
            with self.subTest(payload=payload):
                with tempfile.TemporaryDirectory() as directory:
                    with self.assertRaises(ValueError):
                        self.load(directory, payload)

    def test_empty_rules_allowed_only_with_default_deny(self):
        with tempfile.TemporaryDirectory() as directory:
            loaded = self.load(directory, {"schema_version": 1,
                                           "default": "deny", "rules": []})
            self.assertEqual(loaded["rules"], [])


class CliTests(unittest.TestCase):
    def run_cli(self, argv):
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), \
                contextlib.redirect_stderr(stderr):
            try:
                code = main(argv)
            except SystemExit as exit_error:
                code = exit_error.code
        return code, stdout.getvalue(), stderr.getvalue()

    def test_exit_codes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write(root, "A.java",
                  "package example.web;\nimport example.db.OrderRepository;\n")
            deny = write(root, "deny.json", json.dumps(
                {"schema_version": 1, "rules": [
                    {"id": "no-db", "effect": "deny",
                     "from": "example.web", "to": "example.db"}]}))
            allow = write(root, "allow.json", json.dumps(
                {"schema_version": 1, "rules": [
                    {"id": "ok", "effect": "allow",
                     "from": "example.web", "to": "example.db"}]}))
            broken = write(root, "broken.json", "{oops")

            code, out, _ = self.run_cli([str(root), "--rules", str(deny)])
            self.assertEqual(code, 1)
            self.assertEqual(json.loads(out)["status"], "fail")

            code, out, _ = self.run_cli([str(root), "--rules", str(allow)])
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(out)["status"], "pass")

            code, _out, err = self.run_cli([str(root), "--rules", str(broken)])
            self.assertEqual(code, 2)
            self.assertIn("invalid rules file", err)

            code, out, _ = self.run_cli([str(root)])
            self.assertEqual(code, 0)
            self.assertIn("packages", json.loads(out))


if __name__ == "__main__":
    unittest.main()
