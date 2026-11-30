# CampusFix — Engineering, Security & Agent Rules

**Status:** Mandatory Project Governance  
**Last Verified:** 2026-11-30

---

## 1. Mandatory Coding Standards

- **Backend (Python / FastAPI):**
  - Follow existing module boundaries: SQLAlchemy models in `backend/models/`, Pydantic schemas in `backend/schemas/`, dependencies in `backend/api/deps.py`, route handlers in `backend/api/routers/`, and reusable domain logic in `backend/services/`.
  - Validate all request payloads with Pydantic schemas; never trust raw dict inputs or client-supplied role/status fields.
  - Keep functions focused and avoid duplicating authorization or state-transition logic.
- **Frontend (React / Vite / Tailwind CSS v4):**
  - Use `apiClient` (`frontend/src/api/client.js`) and domain API wrappers (`frontend/src/api/*.js`) rather than scattered raw `fetch` calls (exception: `ComplaintAttachment.jsx` uses `fetch` for authenticated `Blob` retrieval).
  - Reuse shared UI components in `frontend/src/components/ui/` (`Card`, `Button`, `Alert`, `Badge`, `StatusBadge`, `PriorityBadge`, `Spinner`, `ActivityTimeline`, `BrandLogo`).
  - Preserve `npm run lint` (`oxlint`) with 0 errors and `npm run build` (`vite build`) passing.

---

## 2. Security Requirements

- **Zero Secrets in Git:** Never commit `.env`, `.env.local`, `backend/staff_list.json`, `*.db`, Firebase service-account JSON files, private keys, JWT `SECRET_KEY`, `DATABASE_URL`, `ADMIN_PASSWORD`, or S3/WhatsApp credentials.
- **Password Hashing & Strength:** Always hash passwords with `get_password_hash` (`passlib` bcrypt) in `backend/core/security.py`. All forced password rotations (`must_change_password=True`), admin-created accounts, and admin manual resets enforce `8..100` characters. Non-forced regular password changes (`must_change_password=False`) should also enforce `>= 8` characters *(mandatory security goal; currently only enforced on bootstrap, admin create/reset, and `must_change_password` rotation)*.
- **Public Registration Disabled:** `POST /api/v1/auth/register` MUST remain disabled (`HTTP 403 Forbidden`) unless an explicit, approved institutional onboarding design replaces it.
- **Upload Hardening:** Never bypass `_read_upload_bounded`, `_detect_image_format`, `_validate_and_sanitize_image`, or `validate_object_id` in `upload.py` / `storage_service.py`. Never serve uploaded files without verifying complaint ownership/assignment/admin role.
- **Read-Only Inspection Scripts:** Any diagnostic DB script (like `backend/check_staff_counts.py`) must enforce `SET TRANSACTION READ ONLY` and read `DATABASE_URL` strictly from environment variables.

---

## 3. Authentication, Push & Authorization Rules

- Every protected endpoint must depend on `get_current_user`, `require_password_changed`, `require_student`, `require_staff`, or `require_admin` from `backend/api/deps.py`.
- `get_current_user` must reject users where `not user.is_active or user.account_status != "active"`.
- `require_password_changed` (used by `require_staff`, `require_student`, `notifications`, and `upload`) must reject `student` or `staff` users where `current_user.must_change_password` is `True` (`HTTP 403 Forbidden`).
- **Multi-Identifier Login Ambiguity:** `_resolve_login_user` in `auth.py` must reject ambiguous identifier matches (`401`) and normalize email (lowercase) and mobile numbers.
- **Data Isolation:** Students and staff querying complaints they do not own or are not assigned to must receive `HTTP 404 Not Found` (not `403`, to avoid leaking resource existence). Coordinates (`latitude`, `longitude`) are only returned through authorized complaint endpoints.
- **Coordinate Validation:** `latitude` (`-90..90`) and `longitude` (`-180..180`) must be finite, non-boolean numbers and must be supplied together or omitted together (`schemas/complaint.py`).
- **Frontend Route Guards:** All authenticated routes must be wrapped in `ProtectedRoute` with explicit `allowedRoles`, and `staff`/`student` users with `must_change_password === true` must be forced to `/{role}/change-password`.
- **FCM Push Token Isolation:** Never trigger browser notification permission prompts automatically on page load; require explicit user opt-in (`PushNotificationCard`). Defer FCM token sync when `must_change_password` is true, guard against cross-user registration with `authGeneration` / `activeUserId`, and unregister tokens on logout (`POST /api/v1/notifications/fcm-tokens/unregister`).
- **JWT Lifetime & Per-Request DB Verification:** Access tokens have a 7-day lifetime (`ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24 * 7`) without server-side JWT revocation; `get_current_user` MUST verify `is_active` and `account_status == "active"` against the database on every request.
- **Brute-Force Protection (Required):** `POST /api/v1/auth/login` MUST enforce login rate limiting and brute-force protection *(mandatory security requirement; not yet implemented in `auth.py`)*.

---

## 4. Database & Migration Safety

- **Alembic Only:** All schema changes must be authored as Alembic migrations in `backend/alembic/versions/` with both `upgrade()` and `downgrade()` implemented.
- **SQLite Compatibility:** Use `op.batch_alter_table(...)` when altering existing tables so migrations work on both SQLite (dev/test) and PostgreSQL (prod).
- **PostgreSQL Enum Safety:** Avoid duplicate `CREATE TYPE` errors when adding or referencing SQLAlchemy `Enum` types (e.g., `d4e5f6a7b8c9` uses `ALTER TYPE complaintstatus ADD VALUE IF NOT EXISTS 'invalid'` in an autocommit block on PostgreSQL).
- **No Unapproved Migrations:** Never run `alembic upgrade` or `alembic downgrade` against production without explicit authorization and backup verification.

---

## 5. API Design Conventions

- Prefix all API routes with `/api/v1/<domain>`.
- Use `PATCH` for partial state/profile/assignment/status updates, `POST` for creation/actions (including `/fcm-tokens`, `/fcm-tokens/unregister`, `/reset-password`), and `GET` for queries.
- Return `response_model` Pydantic schemas on all endpoints; never return raw SQLAlchemy `User` objects containing `password_hash`.
- Record a `ComplaintHistory` entry for every complaint lifecycle mutation (`submitted`, `assigned`, `reassigned`, `unassigned`, `status_changed`, `resolved`, `closed`).
- Record a `PasswordResetAudit` entry for every admin-initiated password reset (`POST /api/v1/admin/users/{user_id}/reset-password`).

---

## 6. Frontend Development Conventions

- Use React Router `NavLink` / `Link` for internal navigation; never hardcode backend origins (always use `import.meta.env.VITE_API_URL || 'http://localhost:8000/api/v1'`).
- Handle loading, error, and empty states explicitly in every page (`Spinner`, `Alert`, empty-state `Card`).
- Maintain responsive layouts using Tailwind breakpoints (`sm:`, `md:`, `lg:`).

---

## 7. Testing Requirements

- **Backend (`pytest`):** All new endpoints, auth rules, state transitions, coordinate validation, FCM dispatch/tokens, password reset audits, storage backends, and bootstrap scripts must have automated tests in `backend/tests/`.
- Tests must use isolated SQLite test databases and never touch production databases.
- **Frontend:** Run `npm run lint` and `npm run build` before considering any frontend change complete.
- Never claim tests or builds passed without executing them after the final edit and observing their output.

---

## 8. Error Handling & Logging

- Raise FastAPI `HTTPException` with accurate HTTP status codes (`400`, `401`, `403`, `404`, `413`, `422`, `503`).
- Never leak stack traces, `SECRET_KEY`, `DATABASE_URL`, Firebase private keys, or raw SQL errors in API responses or CLI stderr messages.
- **Privileged Account-Lifecycle Audit Logging:** Admin password resets persist `PasswordResetAudit` records (`admin_user_id`, `target_user_id`, `mode`, `must_change_password`, `reason`, `created_at`). Staff activation/deactivation and student activation/deactivation do not yet write to a dedicated account-audit table *(future hardening)*.

---

## 9. Git & Version-Control Rules

- Never use `git push --force`, `git reset --hard` on shared history, or rewrite pushed commits on `main`.
- Respect `.gitignore` (`.env`, `.env.local`, `*.db`, `__pycache__/`, `.pytest_cache/`, `backend/uploads/`, `frontend/node_modules/`, `frontend/dist/`, `backend/staff_list.json`).
- Run `git diff --check` and inspect `git status` before committing.

---

## 10. Production Deployment Restrictions

- Never connect to, migrate, seed, or modify the production database unless explicitly instructed.
- Never create real Staff, Student, or Admin accounts in production during development/documentation tasks.
- Never trigger Render or Vercel deployments or modify production environment variables without explicit user approval.
- Never use `STORAGE_BACKEND=local` in Render production (enforced by `get_storage_backend()`).

---

## 11. Rules for AI Coding Agents

- **Inspect First:** Read the actual files before assuming behavior, routes, or schemas.
- **No Unrelated Changes:** Do not refactor unrelated code, reformat untouched files, or add unrequested features without explicit approval.
- **Verify Before Claiming:** Only report file paths, symbols, and test/build results directly observed in tool output.
- **Respect Strict Boundaries:** When asked to only document or audit, do not modify application source code, run migrations, or commit/push.
