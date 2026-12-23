# 0006: Cookie sessions, scrypt passwords, and confirmed account deletion

## Decision

Authenticate users with email + password. Hash passwords with stdlib `scrypt` and a random salt. Store only SHA-256 hashes of random session tokens in PostgreSQL `sessions`, and send the raw token in an `HttpOnly`, `SameSite=Lax` cookie (`Secure` via `SESSION_COOKIE_SECURE`). Scope all workspace queries by `owner_user_id`. Persist conversations/messages in the existing tables during question streaming. Delete account data by deleting the user row (database cascades) and removing owned upload and artifact directories after explicit two-step UI confirmation.

## Why

- No new dependency is needed for secure password hashing or session tokens.
- Storing token hashes limits damage from a database leak; HttpOnly cookies keep tokens out of frontend JavaScript.
- Owner-scoped workspace lookup gives a single authorization check for all child routes without trusting client-supplied ids.
- Existing `users`, `sessions`, `workspaces.owner_user_id`, `conversations`, and `messages` tables were already designed for this shape; only indexes and `messages.run_id` were added.
- Deleting the user row leverages existing foreign-key cascades so files, chunks/embeddings, conversations, messages, feedback, run logs, and traces are removed together; removing directories before commit lets a failed filesystem delete roll back and retry.
- Keeping account deletion behind `/account` with an inline two-step confirmation prevents accidental loss while avoiding a modal.

## Consequences

- Email verification, password reset, and application-level rate limiting are not part of this issue; production deployment should terminate TLS with `SESSION_COOKIE_SECURE=true` and add proxy rate limiting.
- Legacy workspaces with no owner remain hidden but are not deleted by a migration.
- Session lookup joins `sessions` and `users` on each authenticated request; expiry is checked in SQL.
- Conversation history is workspace-scoped through the authenticated workspace rather than a separate user column.
