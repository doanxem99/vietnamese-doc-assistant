# Vietnamese Document and Spreadsheet Assistant

Web app for small-business staff in Vietnam to upload documents and spreadsheets, ask questions in Vietnamese, and get answers with verifiable citations and calculations.

All sample data in this repository is synthetic.

## Quick start

1. Copy `.env.example` to `.env` and set `OPENCODE_API_KEY`.
2. Build the sandbox image and start the stack:

   ```bash
   docker build -f infra/Dockerfile.sandbox -t vda-sandbox:local .
   docker compose up -d --build
   ```

3. Load the synthetic sample workspace with one command:

   ```bash
   python -m evals.load_sample
   ```

   Set `API_BASE_URL` if the API is not at `http://localhost:8000`.

4. Open the web app at `http://localhost:3000` and the API docs at `http://localhost:8000/docs`.

## Development

```bash
python -m pip install -e ".[dev]"
python -m pytest
python -m ruff check .
python -m mypy apps core evals tests
```

See `PROJECT_BRIEF.md` for the full specification and `docs/impl/` for per-issue implementation notes.
