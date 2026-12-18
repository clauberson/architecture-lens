# Read-only CI architecture diff

This document shows how to run a base/head architecture diff on a pull request without running untrusted PR code and without elevated token permissions. The example lives in [examples/ci/architecture-diff.yml](../examples/ci/architecture-diff.yml) and is deliberately **not** an active workflow in this repository.

## Trust model

- The PR author controls every file in the head tree: Python sources, rules JSON, fixtures and Java sources.
- The analyzer is a Python program that reads its inputs as data, but running `python3 head/architecture_lens.py` would still execute PR-authored code. The example never does that.
- The analyzer and the rules come from a trusted base-branch checkout. The head checkout is data only.
- No repository secrets, no write permissions and no network access are needed by the tool itself.

## Invariants of the example

1. The trigger is `pull_request` (`opened`, `synchronize`, `reopened`), never the privileged target variant of that event, which runs with the base repository token.
2. `permissions: contents: read` is set at workflow level; no job or step grants more.
3. Both checkouts use `persist-credentials: false`; the head checkout explicitly names the PR head repository and commit SHA.
4. `actions/checkout` is pinned to a full commit SHA, not a moving tag.
5. The only `run` step invokes `python3 base/architecture_lens.py`; no step invokes anything from `head/`.
6. Rules come from `base/examples/compare/rules.json`, so a PR cannot disable the policy being evaluated.
7. The command is report-only: it exits `0` even when changes or violations are found. Gating is opt-in with `--fail-on-new-cycles` or `--fail-on-new-violations`.

`tests/test_ci_example.py` statically enforces items 1-6 so the example cannot drift into a privileged pattern.

## Reproducible demo (local, no CI required)

From the repository root:

```sh
python3 -m unittest discover -s tests -v
python3 architecture_lens.py --compare examples/compare/base examples/compare/head \
  --rules examples/compare/rules.json --format markdown
```

Expected summary line:

```
Summary: 2 package(s) added, 2 removed, 4 edge(s) added, 3 removed, 0 changed, 1 cycle(s) new, 0 resolved, 0 violation(s) new, 1 resolved.
```

A self-diff must be stable and report no changes:

```sh
python3 architecture_lens.py --compare examples/compare/base examples/compare/base --format markdown
# No architecture changes detected.
```

Golden-fixture tests in `tests/test_compare.py` and reproducibility tests in `tests/test_ci_example.py` pin both outputs so the documented demo cannot silently drift.

## Adoption and release checklist

- [ ] Copy the example to `.github/workflows/architecture-diff.yml`; keep the PR trigger and remove any privileged target trigger.
- [ ] Confirm `permissions: contents: read`, no `env:` block carrying credentials and no secret references anywhere in the job.
- [ ] Confirm both checkouts set `persist-credentials: false` and that actions are pinned to reviewed commit SHAs.
- [ ] Confirm the only `run` step calls `python3 base/architecture_lens.py`, never a path under `head/`.
- [ ] Run the local demo commands and the full unit suite on the exact commit being adopted; record the commit SHA.
- [ ] Exercise the workflow once against a synthetic PR fixture before enabling it for real changes.
- [ ] Decide report-only versus gating. If gating, add the opt-in flags in a separate reviewed change and document branch-protection expectations.
- [ ] Share reports only with authorized reviewers: they contain relative paths, line numbers and package/import names (see [trust boundaries](ARCHITECTURE.md#trust-boundaries)).
- [ ] Use synthetic fixtures in demos; never place confidential source or credentials in test PRs.
- [ ] Record the workflow revision in release notes together with the reviewed analyzer commit.

## Limitations and failure paths

- The diff sees explicit imports only. Rename candidates are unproven; runtime wiring, reflection and same-package use are invisible. A clean diff is not proof of safety.
- The head tree is analyzed with the base-branch analyzer. A PR that changes the analyzer's semantics is measured with the old semantics until the base branch advances; this is intentional.
- Generated-source directories and symlinked files are skipped. An oversized or malformed head tree aborts with exit `2` (see [trust boundaries](ARCHITECTURE.md#trust-boundaries)); the job summary may be partial when a step fails.
- The summary is written through `GITHUB_STEP_SUMMARY`; treat it as potentially sensitive because it contains relative source paths.
- The tool makes no network calls and starts no subprocesses, although GitHub Actions itself needs network access to check out code.
- Reporting findings exits `0`. Do not read a passing check as architecture approval unless the gating flags are deliberately enabled.
