# 0001: Stack and repository layout

## Decision

Use a monorepo with Next.js/TypeScript/Tailwind in `apps/web`, FastAPI/Python 3.12 in `apps/api`, a Python worker in `apps/worker`, shared Python modules in `core/`, evaluation code in `evals/`, and Docker Compose for web, API, worker, PostgreSQL/pgvector, and Redis.

## Why

The brief fixes this stack and service layout. Keeping ingestion, retrieval, agent, sandbox, and LLM code in `core/` lets the API, worker, and evaluation runner share one implementation.

## Consequences

Python checks run from the repository root; web checks run in `apps/web`. Docker Compose is the local integration boundary.
