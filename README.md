# Vietnamese Document and Spreadsheet Assistant

Web app for small-business staff in Vietnam to upload documents and spreadsheets, ask questions in Vietnamese, and get answers with verifiable citations and calculations.

## Problem

Answering a question such as "what discount does this customer get, and how much did that cost us last quarter?" means opening several files and calculating by hand. This app gives the answer with the source page and the calculation shown, or says plainly that the files do not contain the answer.

## Demo

After loading the sample workspace, open `http://localhost:3000` and ask:

1. "Thời hạn thanh toán trong hợp đồng với khách hàng An Nhiên là bao nhiêu ngày?"
2. "Doanh thu tháng nào cao nhất trong năm 2026?"
3. "Áp dụng mức chiết khấu trong hợp đồng của khách hàng Bình Minh vào doanh thu quý 3/2026 thì tổng giảm giá là bao nhiêu?"

All sample data is synthetic.

Saved conversations can be exported to DOCX or PDF with citations and chart artifacts; ready XLSX/CSV files can be exported to XLSX with the `Xuất DOCX`, `Xuất PDF`, and `Xuất XLSX` controls.

Each completed answer shows token count, cost, elapsed seconds, and the routing decision. Simple questions route to the cheaper `CHEAP_LLM_MODEL` (default `hy4-flash`); complex questions use `LLM_MODEL` (default `deepseek-v4.1-flash`). Phase 3 fix evaluation (commit `bf692a2`, 2026-12-26): dev 45 questions × 3 runs 97.8% accuracy, 100.0% citation correctness, 100.0% refusal accuracy, 93.3% stability, 15,990.5 tokens/question, 15.06s median latency; test 15 questions × 1 run 100.0% accuracy, 100.0% citation correctness, 100.0% refusal accuracy, 14,687.8 tokens/question, 11.78s median latency. See `docs/results.md` for before/after numbers, causes, and evaluation-set limitations.

## Quick start

1. Copy `.env.example` to `.env` and set `OPENCODE_API_KEY`.
2. Set `DATA_DIR` in `.env` if you do not use the default `/srv/vda/data`, create the data directory, build the sandbox image, and start the stack:

   ```bash
   sudo mkdir -p /srv/vda/data/{uploads,artifacts} && sudo chown -R "$USER":"$USER" /srv/vda
   docker build -f infra/Dockerfile.sandbox -t vda-sandbox:local .
   docker compose up -d --build
   ```

   The API container mounts the Docker socket and `DATA_DIR` at the same host path so `run_python` sandbox containers can read uploaded files and write artifacts. Mounting the Docker socket gives the API container root-equivalent control of the host Docker daemon; run it only on a trusted local machine or the dedicated production server. The API runs as root in the container, so files it creates under `DATA_DIR` are root-owned on the host; delete them with `sudo` or through the app's account deletion.

3. Load the synthetic sample workspace with one command:

   ```bash
   python -m evals.load_sample
   ```

   The loader signs in with the synthetic sample account, creating it on first run. Defaults are `sample@example.local` / `sample-password-2026`; override with `--email`/`--password` or `SAMPLE_USER_EMAIL`/`SAMPLE_USER_PASSWORD`. Set `API_BASE_URL` if the API is not at `http://localhost:8000`. Running it again reuses the workspace and skips files already uploaded.

4. Open `http://localhost:3000`, sign in with the sample account or create a new account, and use `http://localhost:8000/docs` for API docs. The public `/privacy` page explains storage and model handling; `/account` allows logout and deleting all of the signed-in user's data.

5. Optional admin dashboard: after signing up an account, promote it to admin and open `/admin`:

   ```bash
   docker compose exec db psql -U app -d vietnamese_doc_assistant \
     -c "UPDATE users SET is_admin = true WHERE email = 'you@example.com';"
   ```

   The dashboard reads `report.json` files from `evals/reports` (`EVAL_REPORTS_DIR`, mounted read-only at `/app/evals/reports` in Compose) and shows accuracy, citation, refusal, stability, cost, latency, date, and commit per run.

## Results

Real phase 2 acceptance evaluation on the held-back 15-question test split (3 runs per question, commit `910ca10`, 2026-12-22):

| Metric | Result | Phase 2 target | Status |
|---|---:|---:|---|
| Accuracy | 100.0% | 85.0% | Met |
| Citation correctness | 100.0% | 90.0% | Met |
| Refusal accuracy | 100.0% | 90.0% | Met |
| Stability | 100.0% | 80.0% | Met |
| Cost | 15,647.9 tokens/question | 30% below phase 1 (29,712.8) | Met |
| Latency | 9.69s median | Under 20s | Met |

Phase 2 cut tokens per question 63.1% below the original phase 1 baseline (42,446.9). The phase 1 acceptance run on the same held-back split (commit `304908f`) passed with 100% accuracy, citation, refusal, and stability, 16,014.5 tokens/question, and 14.19s median latency.

The dev split has 45 questions, including the 5 scanned invoices (`q011`-`q015`). The 3-run dev evaluation at commit `79383cc` passed all 33/33 document lookup runs, including those invoice questions.

See `docs/results.md` for actual numbers, report commands, causes, and known limitations. Numbers are not invented; all values come from the recorded evaluation runs.

## Architecture

See `docs/architecture.md` for the service layout, ingestion pipeline, hybrid retrieval, agent loop, sandbox, and security model. Major decisions are recorded in `docs/decisions/`.

## Production deployment

For a single-server production deployment with Caddy HTTPS, API Docker-sandbox wiring, and daily PostgreSQL backups, see [docs/deployment.md](docs/deployment.md). Copy `.env.prod.example` to `.env.prod`, set `DOMAIN`, `POSTGRES_PASSWORD`, and `OPENCODE_API_KEY`, then:

```bash
docker build -f infra/Dockerfile.sandbox -t vda-sandbox:local .
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --build
docker compose -f docker-compose.prod.yml --env-file .env.prod exec api \
  python -m apps.api.accounts create-user --email you@example.com --password 'replace-with-strong-password'
```

Production Compose sets `SIGNUP_ENABLED=false`, so public sign-up is refused and the operator command creates accounts. Reset a password (this also ends all of that user's sessions) with:

```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod exec api \
  python -m apps.api.accounts reset-password --email you@example.com --password 'new-strong-password'
```

Owner deferred cloud provisioning and deployment on 2026-12-24. Local-only phase 3 acceptance and the demo passed on `http://localhost:3000`; see `docs/results.md` and `docs/impl/2026-12-24-issue-28-local-acceptance.md`. The production compose stack remains validated locally only; no public URL, live HTTPS certificate, or deployed backup job exists.

## Development

```bash
python -m pip install -e ".[dev]"
docker build -f infra/Dockerfile.sandbox -t vda-sandbox:local .
python -m pytest
python -m ruff check .
python -m mypy apps core evals tests
python -m evals.run --provider fake --limit 10 --runs 1
```

Web checks:

```bash
cd apps/web
npm run lint
npm run typecheck
npm run format:check
npm run build
```

## Privacy and legal note

The public privacy page at `/privacy` explains in plain Vietnamese what is stored, that content goes to the outside AI provider OpenCode Go, and that deleted data leaves live storage immediately while automatic backups stay up to 14 days by default (accounts restored from backup must be deleted again). Technical names appear at the end. Personal data in customer files may fall under Vietnam's personal data protection rules. Check current legal requirements before opening the app to real businesses. The repository contains only synthetic data.

Known auth limitations: email verification and self-service password reset by email are not included. Production Compose closes sign-up (`SIGNUP_ENABLED=false`); operators create accounts and reset passwords with `python -m apps.api.accounts`. Caddy only terminates HTTPS, routes requests, and caps request bodies at 25 MB; rate limits and concurrency limits run in the app with Redis counters (login/sign-up per client IP, 30 questions per user per day, 2 running questions per user and 20 total), and questions are capped at 4,000 characters.

## Repository map

- `apps/web`: Next.js frontend
- `apps/api`: FastAPI app, routes, migrations
- `apps/worker`: Redis ingestion worker
- `core/`: ingestion, retrieval, sandbox, agent, LLM, storage, repository
- `evals/`: synthetic data generators, question set, runner, reports
- `infra/`: Dockerfiles and compose support
- `docs/`: architecture, decisions, results, implementation notes
