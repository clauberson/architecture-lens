# Changelog

## Unreleased

- Initial experimental CLI foundation for Architecture Lens.
- Documented source-analysis trust boundary: local-only reads, symlink and generated-source exclusions, resource limits, output scope and failure paths, with regression tests.
- Configurable allow/deny security boundary rules (`--rules` JSON policy) with rule and source-line evidence, fail-closed validation and a synthetic example fixture.
- Package dependency graph (`--graph json|mermaid`) resolving imports as internal/external/unknown with deterministic SCC cycle detection, opt-in `--fail-on-cycles` CI gating and a synthetic cycle fixture.
- Parser-backed Java extractor (standard-library lexer plus compilation-unit header parser, ADR-002) replacing the line heuristic: comments, strings and text blocks can no longer fake declarations, multiline declarations are found, and malformed files fail closed with file/line evidence and exit `2`.
- Base/head architecture diff (`--compare BASE`, `--format json|markdown`) across source trees or offline inventory/graph reports: deterministic packages/edges/cycles added, removed, changed, new and resolved, possible package renames flagged without claiming proof, missing evidence marked, policy and violation changes with `--rules` or `--base-rules`/`--head-rules`, opt-in `--fail-on-new-cycles`/`--fail-on-new-violations` CI gating and a synthetic base/head fixture.
- Bilingual documentation, tests, CI and security policy.
- Least-privilege GitHub Actions example for report-only architecture diffs on pull requests, with a locally reproducible synthetic demo, adoption checklist and static workflow guards.

No versioned release has been published.
