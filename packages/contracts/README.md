# revenueos-contracts

Versioned, pure data contracts for Revenue OS (blueprint §9, §10, §15.2).
Pydantic v2 models + JSON Schema export. This package must never import
FastAPI, SQLAlchemy, Temporal, OpenAI or any I/O library (enforced by a test).

Human-facing documentation, the contract index and versioning rules live in
[`docs/contracts/README.md`](../../docs/contracts/README.md).

```bash
cd packages/contracts
uv venv && uv pip install -e '.[dev]'
.venv/bin/pytest
.venv/bin/python scripts/export_schemas.py          # writes docs/contracts/schemas/*.json
.venv/bin/python scripts/export_schemas.py --check  # CI drift check (exit 1 on drift)
```
