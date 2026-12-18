"""Guards for the documented least-privilege CI example and its demo."""
import io
import re
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from architecture_lens import main

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / "examples" / "ci" / "architecture-diff.yml"
DOC = ROOT / "docs" / "CI-INTEGRATION.md"
BASE = ROOT / "examples" / "compare" / "base"
HEAD = ROOT / "examples" / "compare" / "head"
RULES = ROOT / "examples" / "compare" / "rules.json"


class CiExampleTests(unittest.TestCase):
    def run_cli(self, *arguments):
        stdout = io.StringIO()
        with redirect_stdout(stdout):
            code = main([str(argument) for argument in arguments])
        return code, stdout.getvalue()

    def test_workflow_uses_only_least_privilege_patterns(self):
        text = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("on:\n  pull_request:", text)
        self.assertNotIn("pull_request_target", text)
        self.assertIn("permissions:\n  contents: read", text)
        self.assertNotIn("permissions: write", text)
        self.assertNotRegex(text, r"(?m)^\s*env\s*:")
        self.assertNotIn("secrets.", text)
        self.assertEqual(text.count("persist-credentials: false"), 2)
        uses = re.findall(r"^\s*uses:\s*(\S+)", text, re.M)
        self.assertEqual(len(uses), 2)
        for value in uses:
            self.assertRegex(value, r"^[^@]+@[0-9a-f]{40}$")
        # The analyzer is trusted; the head tree is data only.
        self.assertIn("python3 base/architecture_lens.py", text)
        self.assertNotIn("python3 head/", text)
        self.assertIn("path: base", text)
        self.assertIn("path: head", text)
        self.assertIn("--rules base/examples/compare/rules.json", text)

    def test_documented_demo_is_reproducible(self):
        arguments = (HEAD, "--compare", BASE, "--rules", RULES,
                     "--format", "markdown")
        first_code, first = self.run_cli(*arguments)
        second_code, second = self.run_cli(*arguments)
        self.assertEqual((first_code, second_code), (0, 0))
        self.assertEqual(first, second)
        self.assertTrue(first.startswith("## Architecture diff\n"))
        summary = first.splitlines()[2]
        self.assertIn(summary, DOC.read_text(encoding="utf-8"))

    def test_self_diff_reports_no_changes(self):
        code, output = self.run_cli(BASE, "--compare", BASE,
                                    "--format", "markdown")
        self.assertEqual(code, 0)
        self.assertIn("No architecture changes detected.", output)

    def test_documentation_describes_failure_paths(self):
        text = DOC.read_text(encoding="utf-8")
        self.assertIn("exit `2`", text)
        self.assertIn("GITHUB_STEP_SUMMARY", text)
        self.assertIn("report-only", text)
        self.assertIn("tests/test_ci_example.py", text)


if __name__ == "__main__":
    unittest.main()
