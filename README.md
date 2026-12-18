# Architecture Lens

![Architecture Lens](assets/banner.svg)

[English](README.md) · [Português (Brasil)](README.pt-BR.md) · [Roadmap](docs/ROADMAP.md) · [Architecture](docs/ARCHITECTURE.md)

[![CI](https://github.com/clauberson/architecture-lens/actions/workflows/ci.yml/badge.svg)](https://github.com/clauberson/architecture-lens/actions/workflows/ci.yml)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)

**Status: experimental foundation — pre-release.** No production security guarantee.

Evidence-based Java architecture analysis and security boundary review for code changes.

## Available today

Produce a deterministic package/import inventory from explicitly selected Java source files. Report only syntactic package declarations and explicit imports using a limited line-based heuristic.

Check those imports against explicit allow/deny security boundary rules for sensitive package boundaries, reporting the deciding rule and the source file and line as evidence.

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

## Architecture

```mermaid
flowchart LR
    A[Explicit Java source root] --> B[Bounded local file reads]
    B --> C[Package and import extraction]
    C --> D[Sorted inventory JSON]
```

See [architecture and threat model](docs/ARCHITECTURE.md) for boundaries and assumptions.

## Limitations

This is not a Java parser, call graph, vulnerability scanner or runtime dependency analyzer. Comments, text blocks, unusual formatting and generated code may cause false positives or negatives. Boundary rules only see explicit imports: same-package use, fully qualified names in code, reflection and runtime wiring are invisible to them, and a reported violation does not imply exploitability. No builds or project code are executed, and analysis stays read-only.

## Roadmap and contributions

See [ROADMAP](docs/ROADMAP.md) and [GitHub issues](https://github.com/clauberson/architecture-lens/issues) for planned capabilities. Unimplemented features are not presented as available.

Read [CONTRIBUTING](CONTRIBUTING.md), [SECURITY](SECURITY.md) and [CODE_OF_CONDUCT](CODE_OF_CONDUCT.md). Use authorized systems and synthetic examples; do not submit credentials or confidential source.

Licensed under [Apache-2.0](LICENSE).
