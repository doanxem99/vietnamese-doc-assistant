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

   Set `API_BASE_URL` if the API is not at `http://localhost:8000`. Running it again reuses the workspace and skips files already uploaded.

4. Open the web app at `http://localhost:3000` and the API docs at `http://localhost:8000/docs`.

## Results

Real phase 1 evaluation on the held-back 15-question test split (3 runs per question, commit `304908f`, 2026-12-19):

| Metric | Result | Phase 1 target | Status |
|---|---:|---:|---|
| Accuracy | 100.0% | 70.0% | Met |
| Citation correctness | 100.0% | 80.0% | Met |
| Refusal accuracy | 100.0% | 80.0% | Met |
| Stability | 100.0% | 60.0% | Met |
| Cost | 16,014.5 tokens/question | Record only | Recorded |
| Latency | 14.19s median | Under 30s | Met |

See `docs/results.md` for actual numbers, the phase 1 baseline, causes, and known limitations. Numbers are not invented; all values come from the recorded evaluation run.

Phase 2 token-reduction dev measurement (45 questions, 3 runs, commit `79383cc`, 2026-12-20): 14,826.7 tokens/question, 99.3% accuracy, 98.7% citation correctness, 100.0% refusal accuracy, 97.8% stability, 11.42s median latency. This dev split is used for tuning; the held-back test table above remains the phase 1 acceptance baseline.

## Architecture

See `docs/architecture.md` for the service layout, ingestion pipeline, hybrid retrieval, agent loop, sandbox, and security model. Major decisions are recorded in `docs/decisions/`.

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

Personal data in customer files may fall under Vietnam's personal data protection rules. Check current legal requirements before opening the app to real businesses. The repository contains only synthetic data.

## Repository map

- `apps/web`: Next.js frontend
- `apps/api`: FastAPI app, routes, migrations
- `apps/worker`: Redis ingestion worker
- `core/`: ingestion, retrieval, sandbox, agent, LLM, storage, repository
- `evals/`: synthetic data generators, question set, runner, reports
- `infra/`: Dockerfiles and compose support
- `docs/`: architecture, decisions, results, implementation notes
