import unittest
from pathlib import Path

from architecture_lens import inventory

FIXTURE_ROOT = (
    Path(__file__).resolve().parent.parent / "examples" / "maven-multi-module"
)


class MavenFixtureTests(unittest.TestCase):
    def test_maven_multi_module_edges_and_cycle(self):
        first = inventory(FIXTURE_ROOT)
        second = inventory(FIXTURE_ROOT)
        self.assertEqual(first, second)

        self.assertEqual(
            first,
            {
                "schema_version": 1,
                "packages": [
                    {"name": "com.example.api", "imports": []},
                    {
                        "name": "com.example.core",
                        "imports": [
                            "com.example.api.ApiService",
                            "com.example.cycle.CycleNode",
                            "com.example.infra.Repo",
                        ],
                    },
                    {
                        "name": "com.example.cycle",
                        "imports": ["com.example.core.CoreEngine"],
                    },
                    {
                        "name": "com.example.infra",
                        "imports": ["com.example.api.ApiService"],
                    },
                ],
            },
        )
