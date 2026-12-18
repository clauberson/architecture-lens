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

### Scope and locality

- Input is explicitly selected by the operator and treated as untrusted data. Source trees are read from the local filesystem; rules files and offline reports are read only from explicitly named local files.
- Analysis is local-only: no network connections, no subprocesses, no dynamic import or execution of target code, and no builds. Only Python standard-library modules (`argparse`, `json`, `re`, `pathlib`) are used. `tests/test_trust_boundary.py` statically guards against process, network and execution primitives being introduced.
- Run against authorized input in a least-privilege environment. Protect reports and avoid concurrent mutations of input files during analysis.

### Symlinks

- Symlinked `.java` files are skipped. Symlinked directories are not traversed, including on Python versions where `rglob` recurses into links: `_scan` rejects any file with a symlinked parent below the selected root.
- Symlinked rules files and offline report files are rejected (`rules file not found`, `compare input not found`) rather than read through the link.
- A symlink given as the root itself is accepted because the operator selected it explicitly; files below it still get the same checks.

### Resource limits

All limits fail closed: a breach aborts the whole analysis instead of truncating results. Analysing a larger tree requires deliberately changing these constants in code.

| Limit | Value | Applies to | Failure |
| --- | --- | --- | --- |
| `MAX_FILES` | 10000 | `.java` files per scan; excluded files do not count | `ValueError: too many files` |
| `MAX_BYTES` | 1 MiB | each source file and rules file | `ValueError: source file too large` / `rules file too large` |
| `MAX_RULES` | 1000 | entries in a rules JSON list | `ValueError` during rule validation |
| `MAX_REPORT_BYTES` | 16 MiB | each offline report | `ValueError: compare report too large` |
| `MAX_REPORT_PACKAGES` | 10000 | packages in an offline report | `ValueError` during snapshot validation |
| `MAX_REPORT_EDGES` | 100000 | imports/edges in an offline report | `ValueError` during snapshot validation |

### Generated code exclusions

Directory components named `generated`, `generated-sources` or `generated-test-sources` are skipped anywhere below the root, covering Maven `target/generated-sources/...` and Gradle `build/generated/...`. Skipping is silent and happens before reading or counting a file, so generated code cannot inflate the file limit or appear as evidence. Matching is name-based, so hand-written source placed under one of those directory names is skipped too; the explicitly selected root is never excluded, even when it is named `generated`.

### Output and sensitive data

- Reports contain package and import names, relative source paths and line numbers, rule ids and counts. They never contain file contents, literals, comments or credentials. Parse errors name a relative `path:line`; source-tree limit errors produce a generic CLI message that does not echo paths.
- Reports are evidence limited to supported checks; unknown facts must not be interpreted as safe. Treat reports as potentially sensitive when the analysed tree is confidential and share them only with authorized reviewers. Rules files contain package prefixes and ids only; the tool does not read secrets from configuration.

### Error behavior and failure paths

- Missing or non-directory root: `ValueError("expected directory")`, CLI exit `2`.
- Malformed Java: `ParseError` with relative `path:line`, CLI exit `2`, no partial result.
- Invalid rules or offline report: `ValueError`, CLI exit `2`; report errors name the offending path, source-tree errors do not.
- Limit breach: `ValueError`, CLI exit `2` with a generic message for source trees.
- Findings (boundary violations, cycles, new diff findings) default to exit `0`; `--fail-on-cycles`, `--fail-on-new-cycles` and `--fail-on-new-violations` opt into exit `1` for CI gating.
- Regression coverage: `tests/test_trust_boundary.py` covers limits, symlinks, generated exclusions, output scope and the no-execution/no-network guard; `tests/test_parser.py` covers parse failures.

## Known limitations

This is not a full Java parser, call graph, vulnerability scanner or runtime dependency analyzer: only the package/import header is grammar-parsed, bodies are lexically validated and delimiter-checked, unicode escapes are not translated, and module imports are rejected explicitly. Boundary rules and cycle detection see explicit imports only: same-package use, fully qualified names in code, reflection and runtime wiring are invisible, so a clean report is not proof a boundary holds at runtime or that no cycle exists. Unknown edges mark imports that could not be resolved to a declared package; they are excluded from the graph rather than guessed, so cycles through undeclared packages are not reported. The base/head diff compares explicit-import structure only: rename candidates are unproven, a rename that rewrites its own imports is a plain removal plus addition, and a cycle whose membership changes is reported as one cycle resolved plus another new. No builds or project code are executed. Generated-source exclusions and symlink skips are policy-based: hand-written source under a `generated*` directory or behind a symlink is invisible to the scan. Resource limits are fixed and fail closed; an oversized tree is refused rather than partially reported.

## ADR-001: initial implementation

Use Python 3.11+ and the standard library for a small, inspectable foundation and reproducible tests. Defer new dependencies until their security, licensing and maintenance impact has been evaluated. The implementation language is a starting decision, not a restriction on future architecture.

## ADR-002: Java extractor

Use a standard-library lexer plus header parser instead of a third-party Java parser; the comparison (javalang, tree-sitter-java, JavaParser) and the revisit trigger live in [ADR-002](ADR-002-java-extractor.md).

## Future design

Review the [roadmap](ROADMAP.md). Future integrations require explicit trust assumptions, fixture-driven tests and documented non-goals. The pull-request integration is specified in [CI integration](CI-INTEGRATION.md): a pinned, report-only example workflow that reads PR trees as data and runs the analyzer from a trusted base checkout.
