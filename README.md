# Architecture Lens

![Architecture Lens](assets/banner.svg)

[English](README.md) · [Português (Brasil)](README.pt-BR.md) · [Roadmap](docs/ROADMAP.md) · [Architecture](docs/ARCHITECTURE.md)

[![CI](https://github.com/clauberson/architecture-lens/actions/workflows/ci.yml/badge.svg)](https://github.com/clauberson/architecture-lens/actions/workflows/ci.yml)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)

**Status: experimental foundation — pre-release.** No production security guarantee.

Evidence-based Java architecture analysis and security boundary review for code changes.

## Available today

Produce a deterministic package/import inventory from explicitly selected Java source files. Report only syntactic package declarations and explicit imports using a limited line-based heuristic.

## Quick start

Requires Python 3.11+; no third-party runtime packages.

```sh
git clone https://github.com/clauberson/architecture-lens.git
cd architecture-lens
python3 -m architecture_lens examples/java
python3 -m unittest discover -s tests -v
```

Expected behavior: {"schema_version":1,"packages":[{"name":"example.app","imports":["java.util.List"]}]}

## Architecture

```mermaid
flowchart LR
    A[Explicit Java source root] --> B[Bounded local file reads]
    B --> C[Package and import extraction]
    C --> D[Sorted inventory JSON]
```

See [architecture and threat model](docs/ARCHITECTURE.md) for boundaries and assumptions.

## Limitations

This is not a Java parser, call graph, vulnerability scanner or runtime dependency analyzer. Comments, text blocks, unusual formatting and generated code may cause false positives or negatives. No builds or project code are executed.

## Roadmap and contributions

See [ROADMAP](docs/ROADMAP.md) and [GitHub issues](https://github.com/clauberson/architecture-lens/issues) for planned capabilities. Unimplemented features are not presented as available.

Read [CONTRIBUTING](CONTRIBUTING.md), [SECURITY](SECURITY.md) and [CODE_OF_CONDUCT](CODE_OF_CONDUCT.md). Use authorized systems and synthetic examples; do not submit credentials or confidential source.

Licensed under [Apache-2.0](LICENSE).
