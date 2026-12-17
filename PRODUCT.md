# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

Next.js, TypeScript, Tailwind CSS, FastAPI, PostgreSQL/pgvector, Redis, Docker sandbox. Existing repository decisions from PROJECT_BRIEF.md.

## Users

Staff at Vietnamese small businesses (5 to 50 people: shops, distributors, small offices). They are not technical. They work with contracts, price lists, invoices, and sales/expense/inventory spreadsheets.

## Product Purpose

Let staff upload their own documents and spreadsheets, ask questions in Vietnamese, and receive answers they can verify. Success means an answer arrives in about a minute with source page and calculation evidence, instead of 30 minutes of manual lookup.

## Positioning

Every answer must show its evidence: document claims cite file and page; calculated numbers show the code and rows that produced them; if files lack the answer, the app says so.

## Operating Context

Users ask practical business questions across contracts and spreadsheets. The interface and answers are Vietnamese; repository docs are English. The product is also a portfolio and AI-agent competition project, so accuracy, stability, and token cost matter.

## Capabilities and Constraints

Workspace creation, file upload (PDF, DOCX, XLSX, CSV), processing status, document Q&A with numbered citations, spreadsheet calculations, mixed questions, honest refusal, streaming answers, and clickable source passages. Phase 2 adds OCR, self-check, data cleaning, feedback, and token reduction. Phase 3 adds login, history, deletion, export, routing, dashboard, and deployment.

## Brand Commitments

No existing brand assets. Interface must be Vietnamese, compact, and responsive. No emoji or decorative icon clutter.

## Evidence on Hand

Synthetic sample corpus and 60-question evaluation set in `evals/`. Real evaluation results are in `docs/results.md`. No real customer documents are committed.

## Product Principles

1. Evidence before confidence: citations and calculation artifacts are always visible.
2. One workspace, one task: upload, ask, and verify without leaving the page.
3. Compact clarity: dense enough for business work, readable at every viewport.
4. Honest refusal: missing information is stated plainly, never invented.
5. Every result is reproducible from synthetic data and recorded evaluation runs.

## Accessibility & Inclusion

Keyboard-accessible controls, visible focus states, semantic landmarks, labelled inputs, live regions for streaming status, and text contrast meeting WCAG AA.

## Assumptions

This product record was inferred from PROJECT_BRIEF.md because the owner asked for autonomous pipeline execution and no separate product interview was available. Visual direction and interaction choices are code-led for an Operate surface.
