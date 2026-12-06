# Synthetic Maven Multi-Module Fixture

This synthetic fixture models a small multi-module Java project with:

- **Allowed edge:** `com.example.infra` -> `com.example.api.ApiService`
- **Forbidden layering edge:** `com.example.core` -> `com.example.infra.Repo`
- **Cyclic package relationship:** `com.example.core` <-> `com.example.cycle` (`CoreEngine` imports `com.example.cycle.CycleNode`, and `CycleNode` imports `com.example.core.CoreEngine`)
