# Security policy

This project is experimental and not a substitute for a security assessment. Only the current default branch is considered for fixes until a supported release is published.

## Report privately

Use [GitHub private vulnerability reporting](https://github.com/clauberson/architecture-lens/security/advisories/new). Do not post exploitable details, credentials or private data in public issues. Include affected revision, impact, safe reproduction using synthetic inputs, and proposed mitigation if available.

There is no guaranteed response SLA. Coordinate public disclosure with maintainers when practical.

## Boundaries

Use only systems, files and artifacts you own or are authorized to inspect. Do not execute untrusted input, upload sensitive reports or rely on a negative finding as proof of safety. This is not a full Java parser, call graph, vulnerability scanner or runtime dependency analyzer. No builds or project code are executed. Analysis is read-only and local-only; see the [trust boundaries](docs/ARCHITECTURE.md#trust-boundaries) for symlinks, generated-source exclusions, resource limits, report contents and exit behavior. Generated-source directories are excluded, so hand-written source placed there is invisible to the scan.
