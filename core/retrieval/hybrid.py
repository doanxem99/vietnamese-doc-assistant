# Changing EMBEDDING_MODEL changes the vector space; re-upload all files so chunks are re-embedded.
from __future__ import annotations

from collections import defaultdict
from typing import Any
from uuid import UUID

import psycopg
from pydantic import BaseModel, ConfigDict

from core.ingestion.chunking import MAX_CHUNK_CHARS
from core.ingestion.normalization import build_search_query_terms
from core.llm import Embedder

MAX_PASSAGE_CHARS = MAX_CHUNK_CHARS
CANDIDATE_LIMIT = 20
RRF_K = 60


class RetrievedChunk(BaseModel):
    model_config = ConfigDict(frozen=True)

    chunk_id: UUID
    file_id: UUID
    file_name: str
    page_number: int | None
    section: str | None
    text: str
    score: float
    needs_ocr: bool = False
    file_type: str | None = None


def _as_uuid(value: UUID | str) -> UUID:
    return value if isinstance(value, UUID) else UUID(value)


def _vector_literal(vector: list[float]) -> str:
    return "[" + ",".join(f"{value:.12g}" for value in vector) + "]"


class HybridRetriever:
    def __init__(self, conn: psycopg.Connection[Any], embedder: Embedder) -> None:
        self._conn = conn
        self._embedder = embedder

    def search(
        self,
        workspace_id: UUID | str,
        query: str,
        *,
        file_filter: str | None = None,
        limit: int = 5,
    ) -> list[RetrievedChunk]:
        if not query.strip() or limit <= 0:
            return []
        workspace_uuid = _as_uuid(workspace_id)
        embedding_response = self._embedder.embed([query])
        if not embedding_response.vectors:
            return []
        vector_literal = _vector_literal(embedding_response.vectors[0])
        file_pattern = f"%{file_filter}%" if file_filter else None

        vector_rows = self._vector_rows(
            workspace_uuid, vector_literal, file_pattern, CANDIDATE_LIMIT
        )
        keyword_rows = self._keyword_rows(workspace_uuid, query, file_pattern, CANDIDATE_LIMIT)

        scores: dict[UUID, float] = defaultdict(float)
        rows: dict[UUID, dict[str, Any]] = {}
        for rank, row in enumerate(vector_rows, start=1):
            chunk_id = row["chunk_id"]
            scores[chunk_id] += 1.0 / (RRF_K + rank)
            rows.setdefault(chunk_id, row)
        for rank, row in enumerate(keyword_rows, start=1):
            chunk_id = row["chunk_id"]
            scores[chunk_id] += 1.0 / (RRF_K + rank)
            rows.setdefault(chunk_id, row)

        ordered_ids = sorted(scores, key=lambda chunk_id: (-scores[chunk_id], str(chunk_id)))
        return [
            RetrievedChunk(
                chunk_id=rows[chunk_id]["chunk_id"],
                file_id=rows[chunk_id]["file_id"],
                file_name=rows[chunk_id]["file_name"],
                page_number=rows[chunk_id]["page_number"],
                section=rows[chunk_id]["section"],
                text=str(rows[chunk_id]["content"])[:MAX_PASSAGE_CHARS],
                score=round(scores[chunk_id], 6),
                needs_ocr=bool(rows[chunk_id]["needs_ocr"]),
                file_type=rows[chunk_id].get("file_type"),
            )
            for chunk_id in ordered_ids[:limit]
        ]

    def _vector_rows(
        self,
        workspace_id: UUID,
        vector_literal: str,
        file_pattern: str | None,
        limit: int,
    ) -> list[dict[str, Any]]:
        conditions = ["c.workspace_id = %s", "c.embedding IS NOT NULL"]
        params: list[Any] = [workspace_id]
        if file_pattern is not None:
            conditions.append("f.original_name ILIKE %s")
            params.append(file_pattern)
        params.extend([vector_literal, limit])
        sql = f"""
            SELECT c.id AS chunk_id, c.file_id, f.original_name AS file_name,
                   f.file_type, c.page_number, c.section, c.content, c.needs_ocr
            FROM chunks c
            JOIN files f ON f.id = c.file_id AND f.workspace_id = c.workspace_id
            WHERE {" AND ".join(conditions)}
            ORDER BY c.embedding <=> %s::vector, c.id
            LIMIT %s
        """
        return list(self._conn.execute(sql, params).fetchall())

    def _keyword_rows(
        self,
        workspace_id: UUID,
        query: str,
        file_pattern: str | None,
        limit: int,
    ) -> list[dict[str, Any]]:
        terms = build_search_query_terms(query)
        if not terms:
            return []
        tsquery = " || ".join("plainto_tsquery('simple', %s)" for _ in terms)
        conditions = [
            "c.workspace_id = %s",
            "c.needs_ocr = false",
            f"c.search_vector @@ ({tsquery})",
        ]
        params: list[Any] = [*terms, workspace_id, *terms]
        if file_pattern is not None:
            conditions.append("f.original_name ILIKE %s")
            params.append(file_pattern)
        params.append(limit)
        sql = f"""
            SELECT c.id AS chunk_id, c.file_id, f.original_name AS file_name,
                   f.file_type, c.page_number, c.section, c.content, c.needs_ocr,
                   ts_rank_cd(c.search_vector, ({tsquery})) AS keyword_score
            FROM chunks c
            JOIN files f ON f.id = c.file_id AND f.workspace_id = c.workspace_id
            WHERE {" AND ".join(conditions)}
            ORDER BY keyword_score DESC, c.id
            LIMIT %s
        """
        return list(self._conn.execute(sql, params).fetchall())


def get_chunk(
    conn: psycopg.Connection[Any],
    *,
    workspace_id: UUID | str,
    chunk_id: UUID | str,
) -> RetrievedChunk | None:
    row = conn.execute(
        """
        SELECT c.id AS chunk_id, c.file_id, f.original_name AS file_name,
               f.file_type, c.page_number, c.section, c.content, c.needs_ocr
        FROM chunks c
        JOIN files f ON f.id = c.file_id AND f.workspace_id = c.workspace_id
        WHERE c.workspace_id = %s AND c.id = %s
        """,
        (_as_uuid(workspace_id), _as_uuid(chunk_id)),
    ).fetchone()
    if row is None:
        return None
    return RetrievedChunk(
        chunk_id=row["chunk_id"],
        file_id=row["file_id"],
        file_name=row["file_name"],
        page_number=row["page_number"],
        section=row["section"],
        text=str(row["content"]),
        score=0.0,
        needs_ocr=bool(row["needs_ocr"]),
        file_type=row["file_type"],
    )
