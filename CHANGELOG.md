# Changelog

## Unreleased

- Initial experimental CLI foundation for Architecture Lens.
- Configurable allow/deny security boundary rules (`--rules` JSON policy) with rule and source-line evidence, fail-closed validation and a synthetic example fixture.
- Package dependency graph (`--graph json|mermaid`) resolving imports as internal/external/unknown with deterministic SCC cycle detection, opt-in `--fail-on-cycles` CI gating and a synthetic cycle fixture.
- Parser-backed Java extractor (standard-library lexer plus compilation-unit header parser, ADR-002) replacing the line heuristic: comments, strings and text blocks can no longer fake declarations, multiline declarations are found, and malformed files fail closed with file/line evidence and exit `2`.
- Bilingual documentation, tests, CI and security policy.

No versioned release has been published.
