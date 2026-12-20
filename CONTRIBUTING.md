# Contributing

Contributions are welcome! Please keep the repository aligned with three core principles:

1. **Zero runtime dependencies:** All scripts in `scripts/` and tests in `tests/` must run on Python 3.11+ standard library only. (`ruff` and `mypy` in `pyproject.toml` are dev-only.)
2. **Evidence before claims:** Never introduce arbitrary AI/SEO scores, unverified Google ranking rumors, or mandatory `llms.txt` / GEO markup recommendations. Cite Google-owned HTTPS documentation when updating Google Search guidance.
3. **Privacy & safety first:** Never commit real client audit outputs, agency names, emails, or credentials. Keep `audits/` git-ignored; use synthetic fixtures in `examples/` and `tests/`.

## Local Verification
Run before opening a pull request:
```bash
python -m compileall -q scripts tests
python -m unittest discover -s tests -v
# Optional dev checks:
ruff check scripts tests
mypy scripts
```
