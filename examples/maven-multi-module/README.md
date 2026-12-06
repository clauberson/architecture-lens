# Synthetic Maven Multi-Module Fixture

This synthetic fixture models a small multi-module Maven/Java project (`pom.xml` aggregator plus `module-api`, `module-core`, and `module-infra` POMs) with:

- **Allowed edge:** `com.example.infra` -> `com.example.api.ApiService`
- **Forbidden layering edge:** `com.example.core` -> `com.example.infra.Repo` (also declared as a `module-core` -> `module-infra` Maven dependency)
- **Cyclic package relationship:** `com.example.core` <-> `com.example.cycle` (`CoreEngine` imports `com.example.cycle.CycleNode`, and `CycleNode` imports `com.example.core.CoreEngine`)

## Limitations

`inventory()` uses a heuristic Java source scanner (not a full Java lexer or Maven POM resolver) and does not parse `pom.xml` dependencies directly. Failure-path tests (`invalid root`, `empty`) live in `tests/test_core.py`.
