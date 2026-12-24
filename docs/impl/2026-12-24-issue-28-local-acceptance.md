# Issue 27/28: Local-Only Acceptance and Demo Implementation

**Owner decision (2026-12-24):** local only. Do not provision or deploy to a cloud server; cloud deployment is deferred. Finish acceptance and the demo on `http://localhost:3000`.

**Goal:** Verify the phase 3 user journey locally with synthetic data, record and self-review the demo video, update docs to match the local-only status, and close #27/#28 with evidence.

**Spec:** GitHub issues #27 and #28, `PROJECT_BRIEF.md` phase 3 acceptance, owner answer "local only" and approval of the local-only plan (no paid held-back rerun).

## Files

- `docs/impl/2026-12-24-issue-28-local-acceptance.md`: this implementation/acceptance record.
- `README.md`: local-only deployment status and acceptance summary.
- `docs/deployment.md`: deployment deferred status.
- `docs/architecture.md`: production deployment status updated.
- `docs/results.md`: phase 3 local acceptance, demo review, and accuracy limitation.
- Local-only environment fix found during acceptance: PR #82 (merged `e26da18`) wires Docker sandbox into dev Compose and documents `DATA_DIR`, Docker socket access, and root-owned files.

## Tasks and Results

- [x] Start local stack with existing `.env` and `DATA_DIR` pointing to `/home/doanxem99/programming/project/vietnamese-doc-assistant/data/local-demo`; build `vda-sandbox:local`; load 14 synthetic sample files.
- [x] Local browser acceptance on `http://localhost:3000`: fresh user signup, `/privacy`, workspace creation, upload of all 14 synthetic files to `Sẵn sàng`, three README demo questions, citation panel, code/output panel, DOCX/PDF/XLSX downloads, `/account` deletion, signed-out state, 26/26 checks passed.
- [x] Deletion check: database user and workspace rows `0` after deletion; workspace upload and artifact directories absent (`404`/missing on disk).
- [x] Accuracy check without new token spend: recorded phase 2 held-back test 100.0% accuracy (`910ca10`) and phase 3 routing dev 100.0% (`88886b7`); local acceptance answers matched q001/q016/q037 expected answers. Limitations: different splits mean this is not a strict held-back regression rerun; owner declined the paid rerun.
- [x] Recorded and self-reviewed local demo video with synthetic data.
- [x] Updated README, deployment, architecture, results docs; PR #82 for the dev-compose sandbox fix merged with CI green; docs PR follows and closes #27/#28.

## Verification Evidence

Acceptance run (fresh synthetic user `accept-1798130256695@example.local`, workspace `364d86c0-c242-4360-9b9b-114ef4a1161e`, 2026-12-24):

| Question | Expected | Result | Model | Tokens | Seconds |
|---|---|---|---|---:|---:|
| q001 payment term An Nhiên | 30 ngày | Pass, citation `customer_contract_an_nhien.pdf` page 3 | `hy4-flash` | 6,423 | 7.46 |
| q016 highest revenue month 2026 | Tháng 03/2026 (843.075.000 đồng) | Pass, Python code/stdout panel | `deepseek-v4.1-flash` | 9,930 | 15.40 |
| q037 Bình Minh Q3 discount | 56.214.130 đồng | Pass, citation `customer_contract_binh_minh.pdf` page 2 | `deepseek-v4.1-flash` | 23,448 | 25.08 |

Exports: DOCX 37,725 bytes (valid document containing q001/q037 answers), PDF 1,535,825 bytes (`%PDF-` header), XLSX 28,198 bytes (openpyxl reads `expenses_2026` first row). Browser responses: only expected signed-out `/auth/me` 401 probes; no page errors; no unexpected HTTP failures.

Demo video self-review (`C:\Windows\Temp\opencode\vda-demo\vda-local-demo.mp4`):

- ffprobe: H.264, 1280x800, 25 fps, 108.28 s, 1,707,314 bytes.
- Frames checked across login, the 14 sample files plus one additional demo upload (`demo_upload_2026.csv`, 15 total), q001 answer + citation panel, q016 output + expanded Python panel, q037 answer + citation panel, DOCX/PDF export controls, account deletion, final signed-out login screen with "Đã xóa toàn bộ dữ liệu và đăng xuất".
- Cursor samples: 4,000 samples; max per-frame jump 27.3 px (under 40 px guideline); zero `(0,0)` samples.
- Privacy: synthetic account/data only; password field masked; no API key, token, or unrelated window visible.
- Location noted in issue #28 and run in `C:\Windows\Temp\opencode\vda-demo`; not committed to the repository.

## Final Checks

- Dev-compose fix PR #82: CI `python`, `web`, `compose` green; cross-model review re-review found no P0-P3 findings.
- Local backend before merge: `pytest` 196 passed, 1 skipped; `ruff check`, `ruff format --check`, `mypy apps core evals tests` passed; fake-provider smoke 100%; dev/prod compose config valid.
- Docs PR: CI `python`, `web`, `compose` green before merge.
- Local stack left running with clean synthetic sample workspace (`sample@example.local`, 14 files ready) and no acceptance/test accounts.

## Accepted Risks and Shortcuts

- `shortcut: owner deferred cloud deployment; public URL, live HTTPS certificate, server firewall, and deployed backup job are unverified. Upgrade when the owner approves a server and domain.`
- `shortcut: accuracy regression check relies on recorded phase 2 test and phase 3 dev runs plus local acceptance answers; no fresh paid held-back test rerun. Upgrade by running the 15-question held-back test split 3x at the release commit.`
- `shortcut: demo video lives in local temp storage, not committed; owner reviews the local file. Upgrade if a committed/video-hosted copy is required.`
- `shortcut: dev API container has root-equivalent Docker socket access and writes root-owned files under DATA_DIR; documented as trusted-machine-only.`
- `shortcut: auth still lacks email verification, password reset, and application-level login rate limiting; documented in README/architecture.`
