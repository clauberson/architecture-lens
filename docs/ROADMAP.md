# Roadmap

All items below are planned, not released. Milestones are scope-based, not dated promises.

## 0.1.0 — Static inventory

- [ ] **Replace line heuristic with a parser-backed Java extractor** — Select maintained Java parser, document license and version support, extract packages/imports and source locations without running builds.
- [ ] **Document source analysis trust boundary** — Define local-only analysis, symlink handling, resource limits, generated code exclusions and sensitive output handling.
- [ ] **Build a synthetic Java multi-module fixture** — Create small Maven source tree with known allowed/forbidden dependencies and cyclic package relationships.

## 0.2.0 — Architecture graph

- [ ] **Resolve package dependencies and detect cycles** — Map internal imports to known packages and distinguish external/unresolved edges; implement deterministic SCC cycle detection.
- [ ] **Add configurable security boundary rules** — Support explicit layer/module allow and deny policies for sensitive package boundaries; report rule and source evidence.

## 0.3.0 — Change review

- [ ] **Compare base and head architecture inventories** — Generate added/removed edges and policy changes across two source trees or offline reports.
- [ ] **Create least-privilege GitHub Actions example** — Document a read-only CI integration for architecture diff using synthetic fixtures; avoid executing untrusted PR code with secrets.

Release gates: passing CI, reviewed security boundaries, reproducible demo, updated changelog and honest limitations. No production readiness claim without evidence.
