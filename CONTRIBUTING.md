# Contributing

Thanks for helping improve Social Connector.

## Ways to help
- **Report a bug:** open an issue with the platform, the tool you called, what you expected, and what happened. Never paste your connector URL, `.env`, or anything from `sessions/`.
- **Fix selectors or search URLs** when a platform changes its layout.
- **Add a platform:** add its home URL to `PLATFORMS` in `server.py`, its login URL and login cookie to `login.py`, and any search URLs to `SEARCH_URLS`.

## Development setup
```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt ruff
playwright install chromium

export CONNECTOR_SECRET=$(openssl rand -hex 24)
python server.py
```

## Before opening a pull request
- `ruff check . && ruff format --check .` passes
- You tested the changed tools against a real page
- One focused change per pull request, with a short description of why

By contributing, you agree that your contributions are licensed under the [MIT License](LICENSE).
