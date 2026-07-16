# EnvVault Backend

Python backend for EnvVault, built with FastAPI, SQLAlchemy 2.0, and
`cryptography` (Fernet) for at-rest secret encryption.

## Development setup

```bash
cd backend
uv venv
uv pip install -e ".[dev]"
```

## Running tests

```bash
uv run pytest
```
