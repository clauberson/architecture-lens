# Architecture and threat model

## Current foundation

Produce a deterministic package/import inventory from explicitly selected Java source files. Report only syntactic package declarations and explicit imports, extracted by a standard-library Java lexer and compilation-unit header parser ([ADR-002](ADR-002-java-extractor.md)). Every file is lexed and delimiter-checked; a malformed file aborts the scan with a parse failure naming file and line (CLI exit `2`) instead of yielding a partial inventory.

With `--rules FILE`, evaluate each import edge against explicit allow/deny boundary rules from a JSON policy (package prefixes, most specific rule decides, deny wins a tie, configurable default for unmatched edges) and report violations with the deciding rule and source file/line evidence. Invalid policies fail closed: exit `2`, nothing checked. A violation is structural evidence of a forbidden dependency, never a claim of exploitability.

With `--graph json|mermaid`, resolve each import against the declared packages: internal only when the most specific declared prefix leaves exactly the imported type, a wildcard naming that package, or a static member; imports sharing a root segment with a declared package but not resolving exactly are unknown and never guessed into the graph; imports with no shared root are external. Dependency cycles are the strongly connected components (iterative Tarjan, sorted nodes and adjacency) of the internal graph, self-imports included, reported in deterministic order. The Mermaid rendering shows declared packages and internal edges only, highlighting cycle members. Reporting cycles exits `0`; `--fail-on-cycles` opts into exit `1` for CI gating, and the default inventory and `--rules` behavior are unchanged.

With `--compare BASE`, diff the positional head against a base, where each side is a source tree or an offline inventory/graph JSON report printed earlier by this tool. Reports are validated strictly (exact schema, known packages, consistent edge kinds/targets, cycles equal to the recomputed SCCs) and fail closed with exit `2`; inventory reports carry no locations, so their edges are marked evidence-absent rather than given invented ones. The deterministic diff reports packages and edges added/removed, edges whose resolution changed, cycles new/resolved, possible package renames (identical non-empty outgoing import set; probable only when the pairing is unique, never proven), and — with `--rules`, or `--base-rules`/`--head-rules` for a policy change — rules added/removed/changed and violations new/resolved. Output is versioned JSON or PR-ready Markdown listing only changes. Reporting a diff exits `0`; `--fail-on-new-cycles` and `--fail-on-new-violations` opt into exit `1` for CI gating.

```mermaid
flowchart LR
    A[Explicit Java source root] --> B[Bounded local file reads]
    B --> C[Package and import extraction]
    C --> D[Sorted inventory JSON]
    C --> E[Boundary rule evaluation]
    F[Explicit JSON rules file] --> E
    E --> G[Violation report JSON]
    C --> H[Import resolution internal/external/unknown]
    H --> I[SCC cycle detection]
    I --> J[Graph JSON or Mermaid]
    K[Base tree or offline report] --> L[Strict snapshot validation]
    A --> L
    L --> M[Deterministic base/head diff]
    M --> N[Diff JSON or PR Markdown]
```

## Trust boundaries

- Input is explicitly selected by the operator and treated as untrusted data.
- The CLI operates locally; no network calls or subprocesses are needed by the analysis.
- Output is evidence limited to supported checks; unknown facts must not be interpreted as safe.
- Run against authorized input in a least-privilege environment. Protect reports and avoid concurrent mutations of input files during analysis.

## Known limitations

This is not a full Java parser, call graph, vulnerability scanner or runtime dependency analyzer: only the package/import header is grammar-parsed, bodies are lexically validated and delimiter-checked, unicode escapes are not translated, and module imports are rejected explicitly. Boundary rules and cycle detection see explicit imports only: same-package use, fully qualified names in code, reflection and runtime wiring are invisible, so a clean report is not proof a boundary holds at runtime or that no cycle exists. Unknown edges mark imports that could not be resolved to a declared package; they are excluded from the graph rather than guessed, so cycles through undeclared packages are not reported. The base/head diff compares explicit-import structure only: rename candidates are unproven, a rename that rewrites its own imports is a plain removal plus addition, and a cycle whose membership changes is reported as one cycle resolved plus another new. No builds or project code are executed.

## ADR-001: initial implementation

Use Python 3.11+ and the standard library for a small, inspectable foundation and reproducible tests. Defer new dependencies until their security, licensing and maintenance impact has been evaluated. The implementation language is a starting decision, not a restriction on future architecture.

## ADR-002: Java extractor

Use a standard-library lexer plus header parser instead of a third-party Java parser; the comparison (javalang, tree-sitter-java, JavaParser) and the revisit trigger live in [ADR-002](ADR-002-java-extractor.md).

## Future design

Review the [roadmap](ROADMAP.md). Future integrations require explicit trust assumptions, fixture-driven tests and documented non-goals. The pull-request integration is specified in [CI integration](CI-INTEGRATION.md): a pinned, report-only example workflow that reads PR trees as data and runs the analyzer from a trusted base checkout.
