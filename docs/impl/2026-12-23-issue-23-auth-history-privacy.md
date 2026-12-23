# Issue 23: Email Login, Saved History, Data Deletion, and Privacy Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give each user an email/password account, owner-scoped workspaces, saved conversation history, a complete delete-all-data action, and a public privacy page, without regressing existing Q&A, spreadsheet, cleaning, or feedback flows.

**Architecture:** Add stdlib scrypt password hashing, hashed bearer session tokens stored in PostgreSQL, and an HttpOnly cookie. Protect every `/workspaces` API route with a current-user dependency and owner-scoped repository queries. Persist conversations/messages in the existing tables during the streaming question route, extend the Next.js workbench with auth/account/privacy pages and sidebar history, and delete owned files plus database rows transactionally enough to retry cleanly.

**Tech Stack:** Python 3.12, FastAPI, psycopg, PostgreSQL 16, stdlib `hashlib`/`secrets`, pytest, Next.js 16 App Router, React 19, TypeScript, Tailwind CSS 4.

**Spec:** GitHub issue #23 and `PROJECT_BRIEF.md`; design reference `PRODUCT.md`, `DESIGN.md`, and impeccable Operate mode.

**Plan path:** this document

## UX/UI Shape Brief (Operate)

- **Job and audience:** Non-technical Vietnamese small-business staff arrive to sign in, resume a past question, review where their files go, and delete their account data with confidence.
- **Outcome and proof:** Sign up/log in, see saved conversations by workspace, reopen answers with citations/artifacts intact, and complete deletion after an explicit two-step confirmation. `/privacy` names local storage/PostgreSQL and the OpenCode Go provider/model settings accurately.
- **Selected direction:** Keep the existing quiet paper workbench: cool surfaces, ink text, teal action, thin rules, tabular numerals, no icons/emoji. `/login` is a compact centered form; header adds an account link; left sidebar adds a compact "Lịch sử" list; `/account` uses plain sections with an inline two-step delete; `/privacy` is readable Vietnamese prose.
- **Scope and boundaries:** Login/signup/logout, auth guard, saved conversations, delete-all, privacy page, docs/tests. No email verification, password reset, admin dashboard, export, or visual-world replacement. Existing workspace, upload, cleaning, chat, citation, code/chart, and feedback flows remain intact.
- **States and ranges:** Auth checking/loading/error; invalid credentials; disabled pending buttons; empty history teaches the next action; long conversation titles truncate; many conversations scroll within sidebar; delete confirm/cancel/pending/error; 375/768 single-column and 1280/1440 three-column workbench. Primary controls stay at least 44px, secondary at least 32px, visible focus rings, semantic labels, live status regions.

## Global Constraints

- All `/workspaces` endpoints and `/auth/me`, `/auth/account` require a valid session. Public server routes: `/health`, `/auth/signup`, `/auth/login`, `/auth/logout` (clearing cookie is always safe). Public web page: `/privacy`.
- Every workspace-owned query filters by the authenticated `owner_user_id`; foreign or missing workspaces return 404, unauthenticated requests return 401.
- Passwords: stdlib `scrypt` with a random 16-byte salt and constant-time comparison; never store/log plaintext. Session tokens: random URL-safe value, only SHA-256 hash stored in `sessions`; cookie `vda_session` is `HttpOnly`, `SameSite=Lax`, `Path=/`, 7-day max age, `Secure` controlled by `SESSION_COOKIE_SECURE`.
- CORS allows configured web origins with credentials and GET/POST/DELETE; no wildcard origin.
- No email verification, password reset, or application-level login rate limiter in #23 (documented limitation; production proxy/deploy handles rate limiting in #27).
- Deletion removes only the authenticated user's account, owned workspaces, dependent rows, uploads, clean copies, and artifacts. Legacy `workspaces.owner_user_id IS NULL` rows stay hidden and are not destructively migrated.
- Keep existing evaluation runner direct-DB behavior (`create_workspace` owner optional); use existing services/dependencies only, no new third-party stack.
- Interface copy and error messages are Vietnamese. No emoji or icons.
- UI quality gate: load impeccable `reference/craft-floor.md` immediately before UI edits; after UI is complete run the detector, audit, and browser checks at 375px, 768px, 1280px, and 1440px until audit score >= 90/100 with no P0/P1 findings.
- Preserve existing comments and `shortcut:` notes unless directly affected.

## Review Focus

- SSE question, artifact image, feedback, file, and clean routes must all check session and workspace ownership; a route that only checks workspace id leaks another user's data.
- Login cookie flags and credentialed CORS must work on `localhost:8000` to `localhost:3000`; `Secure=false` locally and `Secure=true` when configured, with logout deleting the session row and clearing the cookie.
- History messages must persist in order (user then assistant) with citations/artifacts and survive workspace switch/reload; a new conversation must not duplicate on every question, and foreign conversation ids must 404.
- Delete-all must remove rows across all dependent tables and both upload/artifact directories, not touch another user's files, and retry safely if storage removal fails before commit.
- Auth guard must avoid redirect loops on `/login`, show clear Vietnamese errors, handle expired sessions on API 401, and keep mobile layouts usable without overflow; privacy copy must match actual storage/provider settings.

---

### Task 1: Auth primitives, migration, models, and repositories

**Files:**
- Create: `apps/api/migrations/005_auth_history.sql`
- Create: `core/auth.py`
- Modify: `core/models.py`
- Modify: `core/repository.py`
- Test: `tests/test_auth_core.py`

**Interfaces:**
- `core/auth.py`: `SESSION_COOKIE_NAME = "vda_session"`, `SESSION_TTL = timedelta(days=7)`, `PASSWORD_MIN_LENGTH = 8`; `normalize_email(email: str) -> str`, `valid_email(email: str) -> bool`, `hash_password(password: str) -> str`, `verify_password(password: str, password_hash: str) -> bool`, `new_session_token() -> str`, `hash_session_token(token: str) -> str`.
- Password hash format: `scrypt$<n>$<r>$<p>$<salt_b64>$<hash_b64>` with `n=16384`, `r=8`, `p=1`, `dklen=64`, 16-byte random salt. Malformed hashes return `False`.
- Models: `User(id, email, is_admin, created_at)` public; `UserRecord(User)` adds `password_hash: str = Field(exclude=True)`; `Conversation(id, workspace_id, title: str, created_at)`; `ConversationMessage(id, conversation_id, workspace_id, role: Literal["user","assistant"], content, citations: list[dict[str, Any]], artifacts: list[dict[str, Any]], run_id: UUID | None, created_at)`; `ConversationDetail(Conversation)` adds `messages: list[ConversationMessage]`.
- Repository functions in `core/repository.py`: `create_user`, `get_user_by_email`, `get_user_by_id`, `create_session(conn, *, user_id, token_hash, expires_at) -> None`, `get_user_by_session_hash`, `delete_session`, `create_workspace(conn, name, *, owner_user_id: UUID | None = None)`, `list_workspaces_for_user`, `get_workspace_for_user`, `create_conversation(conn, *, workspace_id, title) -> Conversation`, `list_conversations`, `get_conversation`, `add_message(conn, *, conversation_id, workspace_id, role, content, citations, artifacts, run_id=None) -> ConversationMessage`, `list_messages`.
- Migration `005_auth_history.sql`: unique case-insensitive user email index, indexes on `workspaces.owner_user_id`, `sessions.user_id`, `sessions.expires_at`, `messages.run_id`; add `messages.run_id uuid REFERENCES run_logs(id) ON DELETE SET NULL` and its index.

- [x] **Step 1: Write failing tests in `tests/test_auth_core.py`**

Test hashes use scrypt prefix, unique salts, verify correct/wrong/malformed; normalize email case/whitespace and reject missing `@`/domain; session token is random and hash differs from raw. Repository tests create normalized user, duplicate email raises, create/find/delete session with expiry; `create_workspace` owner and `list_workspaces_for_user` exclude other owners; conversation/message round-trip preserves order (user then assistant) and JSON citations/artifacts/run_id.

- [x] **Step 2: Run `pytest tests/test_auth_core.py -q` and watch fail.**

- [x] **Step 3: Implement migration, `core/auth.py`, models, repository functions.**

Use `hashlib.scrypt`/`hmac.compare_digest`/`secrets.token_urlsafe`; `add_message` uses `clock_timestamp()` and `list_messages` orders by `created_at, id`; create conversation/message functions are workspace-scoped.

- [x] **Step 4: Run `pytest tests/test_auth_core.py tests/test_database.py -q` green.**

- [x] **Step 5: Commit** `feat: add auth primitives and history repositories (#23)`.

---

### Task 2: Auth API routes, session cookie, settings, and CORS

**Files:**
- Modify: `apps/api/config.py`
- Modify: `apps/api/dependencies.py`
- Create: `apps/api/routes/auth.py`
- Modify: `apps/api/main.py`
- Modify: `.env.example`
- Test: `tests/test_auth_api.py`, `tests/test_health.py`

**Interfaces:**
- `Settings.session_cookie_secure: bool = False`, from `SESSION_COOKIE_SECURE` (`1/true/yes` => true).
- `get_current_user(request: Request, db: Annotated[...] = Depends(get_db)) -> UserRecord`: read `vda_session` cookie, hash, load non-expired session user; missing/invalid => `HTTPException(401, "Bạn cần đăng nhập để tiếp tục.")`.
- `POST /auth/signup` body `{email, password}` -> 201 public `User`; validates normalized email and password length >= 8; duplicate (case-insensitive) -> 409 `"Email này đã được đăng ký."`; creates user + session, sets cookie.
- `POST /auth/login` body `{email, password}` -> 200 public `User`; wrong email/password -> 401 `"Email hoặc mật khẩu không đúng."`; creates session and sets cookie.
- `POST /auth/logout` -> 204; deletes current session row if cookie present and clears cookie.
- `GET /auth/me` -> 200 public `User`, requires current user.
- Cookie helper sets/deletes `vda_session` with settings flags and max age 7 days.
- `create_app` includes auth router; CORS `allow_credentials=True`, methods include GET/POST/DELETE.

- [x] **Step 1: Write failing API tests**. Signup returns user without hash, `Set-Cookie` includes HttpOnly, SameSite=lax, Path=/; `/auth/me` works with cookie and 401 without; logout clears cookie and session row; login wrong/correct; duplicate case-insensitive 409; short password/invalid email 400; secure flag appears when settings secure true; CORS allows credentials for configured origin.
- [x] **Step 2: Run `pytest tests/test_auth_api.py tests/test_health.py -q` and watch fail.**
- [x] **Step 3: Implement config, dependency, routes, main/CORS, `.env.example`.**
- [x] **Step 4: Run auth/health tests green and `ruff check`/`mypy` on changed Python.**
- [x] **Step 5: Commit** `feat: add email signup, login, logout, and sessions (#23)`.

---

### Task 3: Owner-scoped workspace, file, question, feedback, and artifact APIs

**Files:**
- Modify: `apps/api/routes/workspaces.py`
- Modify: `tests/conftest.py`
- Create: `tests/helpers.py`, `tests/test_authorization.py`
- Modify: `tests/test_workspace_api.py`, `tests/test_streaming_api.py`, `tests/test_feedback_api.py`

**Interfaces:**
- Add `AUTH_REQUIRED` dependency to every existing `/workspaces` route. Resolve workspace via `get_workspace_for_user(conn, workspace_id, user.id)` before any child operation; missing/foreign => 404 `"Không tìm thấy không gian làm việc"`.
- `POST /workspaces` stores `owner_user_id=user.id`; `GET /workspaces` returns only the current user's workspaces.
- File list/get/upload/clean/retry, feedback, question stream, and artifact download all verify the current user's workspace; streaming generator uses the verified workspace id and never accepts a caller-supplied user id.
- `tests/helpers.py`: `signup_user(client, email=..., password=...) -> dict[str, Any]`, `login_user(...)`, and shared `parse_sse` plus fakes reused by streaming/history tests.
- `tests/conftest.py`: `api_client` signs up one default user before yielding so existing tests remain authenticated; add `api_user` fixture returning that user's dict. `db_conn` truncation list remains complete.

- [x] **Step 1: Write failing `tests/test_authorization.py`**: unauthenticated calls to workspace list/create and child routes return 401; user B does not see user A workspaces; B requests to A's file list/upload/clean/retry/question/artifact/feedback return 404; B cannot create files in A workspace; missing cookie on `/workspaces` 401.
- [x] **Step 2: Update direct-app tests to authenticate with helper and seed workspaces with `owner_user_id=api_user["id"]`; keep existing behavior assertions green after implementation.**
- [x] **Step 3: Implement auth dependency and owner-scoped route/repository calls; update workspace model queries to include owner filtering without exposing owner id in public payload.**
- [x] **Step 4: Run `pytest tests/test_authorization.py tests/test_workspace_api.py tests/test_streaming_api.py tests/test_feedback_api.py -q` green.**
- [x] **Step 5: Commit** `feat: scope workspace APIs to authenticated owners (#23)`.

---

### Task 4: Persist conversations and messages; expose history endpoints

**Files:**
- Modify: `apps/api/routes/workspaces.py`
- Modify: `tests/helpers.py` (if shared fakes/imports needed)
- Create: `tests/test_history_api.py`

**Interfaces:**
- `GET /workspaces/{workspace_id}/conversations` -> `list[Conversation]` for current owner, newest first.
- `GET /workspaces/{workspace_id}/conversations/{conversation_id}` -> `ConversationDetail`; foreign/missing => 404 `"Không tìm thấy cuộc trò chuyện"`.
- `AskRequest.conversation_id`: if provided must belong to workspace; if absent create a conversation titled from the first question (whitespace normalized, max 80 chars; fallback `"Cuộc trò chuyện"`).
- Save user message at start of the stream and assistant message after `Agent.run` with exact citation/artifact payloads and `run_id=result.run_id`; commit both; pass `conversation_id` to `Agent`.
- SSE `done` event adds `"conversation_id": "<uuid>"` (existing fields unchanged).
- New conversation does not duplicate across turns; a second question with same id appends two messages.

- [x] **Step 1: Write failing `tests/test_history_api.py`** using authenticated client and scripted LLM/fake sandbox: first question returns `done.conversation_id`; GET list shows one titled conversation; GET detail returns `[user, assistant]` order with expected content, citation, artifact, and `run_id`; second question with same id appends two more in order; empty workspace list `[]`; another user's workspace/conversation returns 404; missing conversation returns 404; unauthenticated returns 401.
- [x] **Step 2: Run `pytest tests/test_history_api.py -q` and watch fail.**
- [x] **Step 3: Implement conversation endpoints and route persistence/injection into the stream.**
- [x] **Step 4: Run history + streaming + authorization tests green.**
- [x] **Step 5: Commit** `feat: persist conversations and expose history API (#23)`.

---

### Task 5: Delete-all account data and authenticated sample loader

**Files:**
- Modify: `core/storage.py`
- Modify: `core/repository.py`
- Modify: `apps/api/routes/auth.py`
- Modify: `evals/load_sample.py`
- Test: `tests/test_account_api.py`, `tests/test_load_sample.py`, `tests/test_storage.py` (if not already covered)

**Interfaces:**
- `FileStorage.delete_workspace(workspace_id: UUID) -> None`: resolve `root/<workspace_id>` and `shutil.rmtree` if exists; never removes root; missing directory is idempotent.
- `delete_user_account(conn, *, user_id: UUID) -> list[UUID]`: lock/select owned workspace ids, delete user row (cascade removes sessions, workspaces, files, chunks, conversations, messages, feedback, run_logs, agent_traces), return workspace ids; does not commit.
- `DELETE /auth/account` (current user required): start DB delete, remove upload and artifact directories for each returned workspace id, commit; on storage error rollback and return 500 without clearing cookie? Clear cookie only after commit. On success 204 + clear cookie.
- `evals/load_sample.py`: `DEFAULT_SAMPLE_EMAIL = "sample@example.local"`, `DEFAULT_SAMPLE_PASSWORD = "sample-password-2026"`; `ensure_sample_session(client, *, email, password) -> None` tries signup and falls back to login on 409/401 conflict; CLI adds `--email`/`--password` defaulting to `SAMPLE_USER_EMAIL`/`SAMPLE_USER_PASSWORD` env or defaults; main calls it before loading workspace. Existing `load_sample_workspace` still expects an authenticated client.
- `.env.example`: document `SESSION_COOKIE_SECURE=false`, `SAMPLE_USER_EMAIL`, `SAMPLE_USER_PASSWORD`.

- [x] **Step 1: Write failing storage/account tests.** Seed user A with workspaces, uploaded file bytes, clean copy, chunk, conversation/messages, feedback, run_log, trace, artifact bytes; seed user B analogous. Delete A's account; assert 204, session cookie cleared, every A row/table count is zero, A upload/artifact directories gone, B rows/files remain. Assert unauthenticated 401. Test storage deletion idempotence and no root removal.
- [x] **Step 2: Write failing loader tests** for `ensure_sample_session` signup success, existing-user login fallback, and invalid credentials failure; update fake API handlers for auth paths.
- [x] **Step 3: Run `pytest tests/test_account_api.py tests/test_load_sample.py -q` and watch fail.**
- [x] **Step 4: Implement storage deletion, account deletion repository/endpoint, loader auth CLI; update `.env.example`.**
- [x] **Step 5: Run account, loader, auth, database tests green.**
- [x] **Step 6: Commit** `feat: delete account data and authenticate sample loader (#23)`.

---

### Task 6: Frontend auth, account, and privacy pages

**Files:**
- Modify: `apps/web/lib/api.ts`
- Create: `apps/web/lib/auth-client.ts` (or equivalent small client hook/helper for current user/401 event)
- Create: `apps/web/components/AuthForm.tsx`
- Create: `apps/web/app/login/page.tsx`
- Create: `apps/web/app/account/page.tsx`
- Create: `apps/web/app/privacy/page.tsx`
- Modify: `apps/web/app/page.tsx`
- Modify: `apps/web/app/layout.tsx` (metadata/account nav only if needed)
- Modify: `docker-compose.yml` (web runtime env for privacy model values; API `SESSION_COOKIE_SECURE`)
- Test: `tests/test_privacy_content.py`

**Interfaces:**
- `lib/api.ts`: `ApiError` with `status`; all `fetch` calls use `credentials: "include"`; `signup(email,password)`, `login(email,password)`, `logout()`, `getMe()`, `deleteAccount()`; 401 on non-auth requests dispatches a browser `vda:unauthorized` event; JSON-returning helper handles 204 responses separately.
- `/login`: public client page; if already authenticated redirect `/`; `AuthForm` with login/signup mode toggle, email/password labels, autocomplete hints, pending/disabled state, Vietnamese errors, `/privacy` link; success routes to `/`.
- Home page: check `getMe()`; unauthorized routes to `/login`; authorized header shows current email link to `/account`; all workspace loading starts only after auth check. Listen for unauthorized event to return to `/login`.
- `/account`: protected client page; shows email, logout button, `/privacy` link, delete-all section with two-step inline confirmation (`Xóa toàn bộ dữ liệu` then `Xác nhận xóa vĩnh viễn`/`Hủy`), pending state and Vietnamese error; success routes to `/login`; explains files, embeddings, conversations, and history removed.
- `/privacy`: public page in Vietnamese naming: app files stored on the app server disk (Docker volume `/data/uploads` and `/data/artifacts`), structured data and embeddings in PostgreSQL/pgvector, model provider OpenCode Go (`OPENCODE_BASE_URL`, chat model `LLM_MODEL`, embedding model `EMBEDDING_MODEL`) receiving queries/passages; no claim of unlisted providers. Runtime env defaults match `core/llm/opencode_go.py` defaults; add those env values to web compose service.
- Style follows `DESIGN.md` tokens only; no new visual world, no emoji/icons, accessible forms and focus states.

- [x] **Step 1: Write failing `tests/test_privacy_content.py`** asserting privacy page source contains PostgreSQL, local upload/artifact storage, OpenCode Go, and model env names/defaults.
- [x] **Step 2: Implement API client auth methods/credentials/204/error event and login/auth form/page.**
- [x] **Step 3: Implement home auth guard/account header, account page with two-step delete/logout, and public privacy page; update compose env and `.env.example`.**
- [x] **Step 4: Run web `npm run lint`, `npm run typecheck`, `npm run format:check`, `npm run build`; run `pytest tests/test_privacy_content.py -q` green.**
- [x] **Step 5: Commit** `feat: add login, account deletion, and privacy page UI (#23)`.

---

### Task 7: Saved conversation history in the workbench

**Files:**
- Modify: `apps/web/lib/api.ts`
- Create: `apps/web/components/ConversationHistory.tsx`
- Modify: `apps/web/components/WorkspaceSidebar.tsx`
- Modify: `apps/web/app/page.tsx`
- Test: `tests/test_history_api.py` already covers backend; frontend verified by typecheck/build/browser.

**Interfaces:**
- `lib/api.ts`: `Conversation`, `ConversationMessage`, `ConversationDetail` types; `listConversations(workspaceId)`, `getConversation(workspaceId, conversationId)`; `DonePayload.conversation_id`; `askQuestionStream(workspaceId, question, handlers, options?: { conversationId?: string | null; signal?: AbortSignal })` sends `conversation_id` in body.
- `ConversationHistory`: Vietnamese "Lịch sử trò chuyện", compact `Cuộc trò chuyện mới` button, scrollable list with truncated titles, active state, empty state teaching first question; disabled during asking; keyboard accessible; no icons.
- `WorkspaceSidebar`: accepts history props and renders history above file list; preserve existing workspace/upload/file/cleaning sections.
- `page.tsx`: load conversations when workspace selected; selecting loads detail into `ChatMessage[]` (citations/artifacts/runId preserved); `Cuộc trò chuyện mới` clears messages and conversation id; asking passes current conversation id; on done update selected conversation id and refresh list; workspace switch resets history/messages/citations; auth 401 returns to `/login`.

- [x] **Step 1: Extend `lib/api.ts` history types/functions and update `askQuestionStream`.**
- [x] **Step 2: Add `ConversationHistory` and wire sidebar/page state and persistence.**
- [x] **Step 3: Run web lint/typecheck/format/build; run backend history tests again.**
- [x] **Step 4: Browser-check signup/login, new conversation, second turn, reload history, reopen citations/artifacts, empty/loading/error states at 375/768/1280/1440.**
- [x] **Step 5: Commit** `feat: show saved conversation history in sidebar (#23)`.

---

### Task 8: UI quality gate, documentation, verification, and PR

**Files:**
- Modify: `README.md`, `docs/architecture.md`
- Create: `docs/decisions/0006-auth-sessions-and-deletion.md`
- Modify: `docs/results.md` only to record any required known limitation if not already in README/architecture (no evaluation number changes)
- Modify: this plan with verification/implementation notes.

**Interfaces:**
- README quick start documents signup/login and synthetic sample loader defaults/overrides, privacy page, and delete-all behavior.
- Architecture/security note describes cookie sessions, scrypt hashing, owner-scoped queries, history persistence, delete-all storage/DB cleanup, auth/public route list, and accepted limitations (no email verification/reset/rate limiter; legacy ownerless rows hidden).
- Decision record captures why PostgreSQL sessions + hashed bearer tokens, scrypt stdlib, and two-step delete rather than alternatives.

- [x] **Step 1: Run full verification in WSL with Docker services up:**
  - `.venv/bin/python -m ruff check .`
  - `.venv/bin/python -m ruff format --check .`
  - `.venv/bin/python -m mypy apps core evals tests`
  - `.venv/bin/python -m pytest -q`
  - `.venv/bin/python -m evals.run --provider fake --limit 10 --runs 1 --output-dir /tmp/eval-smoke`
  - `docker compose config --quiet`
  - web `npm run lint && npm run typecheck && npm run format:check && npm run build`
- [x] **Step 2: Run impeccable audit/detector and viewport checks.** Load `reference/craft-floor.md` before UI edits; after UI complete run `impeccable.cmd detect --json` on changed web UI targets, audit `/login`, `/account`, `/privacy`, and `/` at 375/768/1280/1440, fix P0/P1 and any score below 90 until pass. Record actual result in plan notes.
- [x] **Step 3: Update docs/decision/README/architecture; verify git diff only intended files.**
- [x] **Step 4: Commit docs** `docs: document auth, history, deletion, and privacy (#23)`.
- [x] **Step 5: Run cross-model review before PR (per AGENTS.md): fresh reviewer `opencode-go/qwen3.7-plus` on `git diff main...HEAD`; fix P0/P1 findings, rerun checks, re-review once.**
- [x] **Step 6: Push branch, open PR against `main`, wait for GitHub CI (`python`, `web`, `compose`) green; update issue #23 with final result and close when acceptance is complete. Do not merge without owner action.**

## Implementation Notes and Verification

- Auth/storage: scrypt hashes (`n=16384, r=8, p=1`), SHA-256 session-token hashes in `sessions`, `HttpOnly`/`SameSite=Lax` cookie `vda_session`, `SESSION_COOKIE_SECURE` config. Migration `005_auth_history.sql` adds case-insensitive email unique index, owner/session/message-run indexes, and `messages.run_id`.
- Authorization: all `/workspaces` routes require current user and resolve workspace by `owner_user_id`; other users get 404. Legacy ownerless workspaces remain hidden.
- History: question streaming creates/reuses workspace-owned conversation, saves user message at start and assistant message after verification with citations/artifacts/run id; SSE `done` includes `conversation_id`; GET conversations/detail endpoints feed sidebar/chat. Existing test fixtures updated to sign up authenticated users; old direct-app tests seed owned workspaces.
- Deletion: `DELETE /auth/account` locks owned workspaces, deletes user row (DB cascades), removes upload/artifact directories, commits, and clears cookie; failure rolls back DB. Sample loader signs up/logs in sample account with default credentials or env/CLI overrides.
- Frontend: `/login` signup/login form, auth guard redirects, `/account` logout + inline two-step delete, `/privacy` runtime OpenCode/model/storage copy, header account/privacy links, sidebar history. Auth API calls use `credentials: "include"` and 204 handling; 401 non-auth events return to login. All new UI uses existing DESIGN.md tokens only.

### Verification (2026-12-23)

- WSL checks: `ruff format .`/`ruff check .` pass (122 files formatted), `mypy apps core evals tests` no issues in 84 source files, `pytest -q` **174 passed, 1 skipped**. (Pytest run includes new auth, authorization, history, deletion, storage, loader, privacy tests.)
- Web checks (Windows Node via `cmd` mapping the WSL UNC path): `npm run lint`, `npm run typecheck`, `npm run format:check`, `npm run build` pass.
- Full stack: `docker compose build api worker web`, `docker compose up -d`, `python -m evals.load_sample --api-base-url http://host.docker.internal:8000` created sample workspace with 14/14 ready files.
- Browser flow: verified sample login, question answer with citation + feedback controls, saved history after reload and click-to-reopen, `Cuộc trò chuyện mới` clears chat, account two-step confirmation cancel, signup of a synthetic throwaway user, create workspace, delete-all redirect to `/login`, and deleted credentials rejected on login.
- UI quality gate: loaded `reference/craft-floor.md` before UI edits. Ran `impeccable.cmd detect --json` over changed UI targets: `[]` (no findings). Headless Chrome screenshots at 375, 768, 1280, 1440 for `/login`, `/privacy`, `/`, `/account`: no horizontal overflow; no interactive controls below 24px; desktop workbench and account pages use existing tokens/contrast. Audit: **19/20 (95/100, Excellent)** — one P3: `/favicon.ico` remains 404 (pre-existing, not visual). No P0/P1 findings.

## Accepted Risks and Shortcuts

- `shortcut: email verification, password reset, and application-level login rate limiting are deferred; production deploy #27 should configure HTTPS/SESSION_COOKIE_SECURE and proxy rate limits.`
- `shortcut: legacy workspaces with owner_user_id NULL are hidden but not migrated/deleted; no existing data was modified destructively.`
- `shortcut: browser Lighthouse tool is unavailable in this OpenCode desktop build; responsive/accessibility checks used screenshots, DOM metrics, accessibility snapshots, and manual audit.`

## Completion Criteria

- New user signs up, logs in, logs out, and can only see own workspaces/files.
- Saved conversations survive reload/workspace switch and reopen with citations/artifacts; second turns append in order.
- Delete-all removes every owned DB row and upload/artifact file while leaving other users intact.
- Public privacy page accurately names storage and OpenCode Go model provider; auth guard/pages/history pass UI quality gate.
- All local checks and CI checks `python`, `web`, `compose` pass; docs and decision record updated.
