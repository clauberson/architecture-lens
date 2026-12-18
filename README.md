# Architecture Lens

![Architecture Lens](assets/banner.svg)

[English](README.md) · [Português (Brasil)](README.pt-BR.md) · [Roadmap](docs/ROADMAP.md) · [Architecture](docs/ARCHITECTURE.md)

[![CI](https://github.com/clauberson/architecture-lens/actions/workflows/ci.yml/badge.svg)](https://github.com/clauberson/architecture-lens/actions/workflows/ci.yml)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)

**Status: experimental foundation — pre-release.** No production security guarantee.

Evidence-based Java architecture analysis and security boundary review for code changes.

## Available today

Produce a deterministic package/import inventory from explicitly selected Java source files. Report only syntactic package declarations and explicit imports, extracted by a standard-library Java lexer and compilation-unit header parser (see [ADR-002](docs/ADR-002-java-extractor.md)): declaration-looking text inside comments, strings and text blocks is never reported, multiline declarations are found, and a malformed file fails the whole scan with exit `2` and the file and line as evidence instead of producing a partial inventory.

Check those imports against explicit allow/deny security boundary rules for sensitive package boundaries, reporting the deciding rule and the source file and line as evidence.

Resolve imports into a package dependency graph, distinguishing internal, external and unknown edges, and detect dependency cycles (strongly connected components) with JSON or Mermaid output.

Compare a base and a head architecture — two source trees, two offline inventory/graph JSON reports, or one of each — and get a deterministic diff of packages, edges, cycles and boundary-policy violations as JSON or PR-ready Markdown.

## Quick start

Requires Python 3.11+; no third-party runtime packages.

```sh
git clone https://github.com/clauberson/architecture-lens.git
cd architecture-lens
python3 -m architecture_lens examples/java
python3 -m unittest discover -s tests -v
```

Expected behavior: {"schema_version":1,"packages":[{"name":"example.app","imports":["java.util.List"]}]}

## Security boundary rules

Pass `--rules FILE` with a JSON policy to check every import edge against explicit layer/module rules instead of printing the inventory:

```json
{
  "schema_version": 1,
  "default": "allow",
  "rules": [
    {"id": "web-must-not-use-db", "effect": "deny", "from": "example.web", "to": "example.db"},
    {"id": "web-may-use-service", "effect": "allow", "from": "example.web", "to": "example.service"}
  ]
}
```

```sh
python3 -m architecture_lens examples/boundary --rules examples/boundary/rules.json
```

`from` and `to` are package prefixes: `example.web` matches `example.web` and its subpackages, not `example.webhook`. The target of an import is the package above the imported type, so `example.db.OrderRepository`, `example.db.*` and `import static example.db.Config.VALUE` all cross the `example.db` boundary. The most specific matching rule decides, deny wins a tie, and edges matched by no rule follow `default` (`allow` unless set to `deny` for an allowlist). The synthetic fixture in `examples/boundary` contains one prohibited `example.web` -> `example.db` import, so the command above reports it with its rule, file and line and exits `1`; a clean tree exits `0`. An invalid rules file fails closed with exit `2` and checks nothing. A violation is structural evidence of a forbidden dependency only — it is not a claim that anything is exploitable.

## Dependency graph and cycles

Pass `--graph json` or `--graph mermaid` to resolve every import against the declared packages instead of printing the inventory:

```sh
python3 -m architecture_lens examples/graph --graph json
python3 -m architecture_lens examples/graph --graph mermaid
```

Resolution is conservative. An import is **internal** only when the most specific declared package prefix leaves exactly the imported type (`example.db.OrderRepository` -> `example.db`), a wildcard naming that package (`example.db.*`), or a static member of a type in it (`import static example.db.Config.VALUE`). Imports sharing a root segment with a declared package but not resolving exactly — an undeclared subpackage, a nested type, a missing module — are **unknown** and are never guessed into the graph; imports sharing no root segment with any declared package (for example `java.util.List`) are **external**. The JSON report lists declared packages, every edge with its kind and source file/line evidence, and the dependency cycles: strongly connected components of the internal graph (a package importing itself counts as a cycle), in deterministic sorted order. The Mermaid output draws the internal package graph and highlights cycle members; external and unknown edges appear in the JSON report only.

The synthetic fixture in `examples/graph` has an `example.a` <-> `example.b` cycle, an acyclic `example.c` -> `example.a` edge, one unknown and one external import. Reporting cycles exits `0`; add `--fail-on-cycles` to exit `1` when a cycle is found, for CI gating. An unreadable tree exits `2`. A reported cycle is structural evidence from explicit imports only — same-package use, fully qualified names, reflection and runtime wiring stay invisible, and an unknown edge is not evidence that a dependency is safe or unsafe.

## Base/head architecture diff

Pass `--compare BASE` with the head as the positional argument. Each side is a source tree or an offline JSON report previously printed by this tool (inventory or graph); reports are validated strictly and fail closed with exit `2` on an unknown schema or an inconsistent report, never producing a partial diff:

```sh
python3 -m architecture_lens examples/compare/head --compare examples/compare/base --rules examples/compare/rules.json
python3 -m architecture_lens examples/compare/head --compare examples/compare/base --rules examples/compare/rules.json --format markdown
python3 -m architecture_lens head.json --compare base.json --format markdown
```

The diff is deterministic and sorted: packages added/removed, import edges added/removed (internal, external and unknown, with source file/line evidence), edges whose resolution changed (reported once as changed, not as a removal plus an addition), and dependency cycles new/resolved. Source lines moving alone is not a change. With `--rules FILE` the same policy is evaluated on both sides and violations are reported new/resolved; with `--base-rules` and `--head-rules` the policy itself is diffed too (default change, rules added/removed/changed by id) and each side is evaluated under its own policy. Inventory reports carry no source locations, so their edges are marked `evidence_absent` instead of inventing locations. A removed and an added package with exactly the same non-empty set of outgoing imports are flagged as a possible rename — `probable` when the pairing is unique, `uncertain` when several packages share the set — but structural evidence never proves a rename, and a rename that rewrites its imports appears as a plain removal plus addition. The Markdown format lists only changes (an unchanged comparison is a summary and one line), ready to paste into a pull request.

The synthetic fixture in `examples/compare` removes a prohibited `example.web` -> `example.db` edge, adds an unknown import and a new `example.db`/`example.service` cycle, and renames `example.oldname` to `example.newname`. Reporting a diff exits `0` even when things changed; `--fail-on-new-cycles` and `--fail-on-new-violations` opt into exit `1` for CI gating, and invalid inputs or flag combinations exit `2`.

## Architecture

```mermaid
flowchart LR
    A[Explicit Java source root] --> B[Bounded local file reads]
    B --> C[Package and import extraction]
    C --> D[Sorted inventory JSON]
```

See [architecture and threat model](docs/ARCHITECTURE.md) for boundaries and assumptions, and [CI integration](docs/CI-INTEGRATION.md) for a least-privilege, report-only pull-request example with a reproducible synthetic demo.

## Limitations

This is not a full Java parser, call graph, vulnerability scanner or runtime dependency analyzer: only the package/import header is grammar-parsed, the rest of each file is lexically validated and delimiter-checked, so a syntactically invalid method body with balanced delimiters can pass, and unicode escapes are not translated (a declaration spelled with them is an explicit parse failure). Boundary rules and the dependency graph only see explicit imports: same-package use, fully qualified names in code, reflection and runtime wiring are invisible to them, a reported violation does not imply exploitability, and unknown edges mean the import could not be resolved to a declared package — not that it is safe. The base/head diff inherits those limits: it compares explicit-import structure only, rename candidates are unproven, and a cycle whose membership changes appears as one cycle resolved plus another new. No builds or project code are executed, and analysis stays read-only.

See the [trust boundaries](docs/ARCHITECTURE.md#trust-boundaries) for local-only scope, symlink and generated-source exclusions, resource limits, output scope and exit codes. Directories named `generated`, `generated-sources` or `generated-test-sources` are skipped, so hand-written source placed there is invisible to the scan.

## Roadmap and contributions

See [ROADMAP](docs/ROADMAP.md) and [GitHub issues](https://github.com/clauberson/architecture-lens/issues) for planned capabilities. Unimplemented features are not presented as available.

Read [CONTRIBUTING](CONTRIBUTING.md), [SECURITY](SECURITY.md) and [CODE_OF_CONDUCT](CODE_OF_CONDUCT.md). Use authorized systems and synthetic examples; do not submit credentials or confidential source.

Licensed under [Apache-2.0](LICENSE).
