# Architecture and threat model

## Current foundation

Produce a deterministic package/import inventory from explicitly selected Java source files. Report only syntactic package declarations and explicit imports using a limited line-based heuristic.

With `--rules FILE`, evaluate each import edge against explicit allow/deny boundary rules from a JSON policy (package prefixes, most specific rule decides, deny wins a tie, configurable default for unmatched edges) and report violations with the deciding rule and source file/line evidence. Invalid policies fail closed: exit `2`, nothing checked. A violation is structural evidence of a forbidden dependency, never a claim of exploitability.

```mermaid
flowchart LR
    A[Explicit Java source root] --> B[Bounded local file reads]
    B --> C[Package and import extraction]
    C --> D[Sorted inventory JSON]
    C --> E[Boundary rule evaluation]
    F[Explicit JSON rules file] --> E
    E --> G[Violation report JSON]
```

## Trust boundaries

- Input is explicitly selected by the operator and treated as untrusted data.
- The CLI operates locally; no network calls or subprocesses are needed by the analysis.
- Output is evidence limited to supported checks; unknown facts must not be interpreted as safe.
- Run against authorized input in a least-privilege environment. Protect reports and avoid concurrent mutations of input files during analysis.

## Known limitations

This is not a Java parser, call graph, vulnerability scanner or runtime dependency analyzer. Comments, text blocks, unusual formatting and generated code may cause false positives or negatives. Boundary rules see explicit imports only: same-package use, fully qualified names in code, reflection and runtime wiring are invisible, so a clean report is not proof a boundary holds at runtime. No builds or project code are executed.

## ADR-001: initial implementation

Use Python 3.11+ and the standard library for a small, inspectable foundation and reproducible tests. Defer new dependencies until their security, licensing and maintenance impact has been evaluated. The implementation language is a starting decision, not a restriction on future architecture.

## Future design

Review the [roadmap](ROADMAP.md). Future integrations require explicit trust assumptions, fixture-driven tests and documented non-goals.
