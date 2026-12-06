# Contributing

Thank you for contributing. Open an issue before major changes and use a focused pull request. Preserve existing behavior unless the issue explicitly changes it.

1. Fork the repository and create a branch.
2. Run `python3 -m unittest discover -s tests -v`.
3. Add tests for new behavior, invalid input and security boundaries.
4. Update documentation and changelog where appropriate.
5. Submit a PR describing motivation, evidence, limitations and test results.

Use synthetic fixtures only. Do not commit secrets or confidential files. Keep dependencies minimal; explain trust and licensing tradeoffs for new ones. Report security bugs through [SECURITY.md](SECURITY.md). Contributions are subject to the repository license.
