# Contributing

Use Python 3.12 on the supported Linux target. Start with
[development setup](docs/DEVELOPMENT.md), keep each change focused, and run the
unit tests and public-source audit before proposing a change.

Preserve offline startup protection, cancellation, source-file integrity,
explicit voice selection, and the separation between conversion and optional
cleanup. Add a regression check when changing those behaviors. Use temporary or
synthetic audio in tests; do not attach personal recordings, trained voices,
private job reports or machine-specific settings to a public issue or commit.

Keep heavy distributions in release assets rather than Git. Source exports use
an allowlist: when adding a public file, include it in `build_source.py` and check
that `python3 tools/check_public_source.py` passes.
