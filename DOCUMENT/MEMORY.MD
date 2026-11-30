# CampusFix — Project Memory & Engineering Context

**Status:** Active Master Reference  
**Last Updated:** 2026-11-30

---

## 1. Project Background

CampusFix is a college campus maintenance and complaint management system built with FastAPI, SQLAlchemy/Alembic, and React (Vite + Tailwind CSS v4). Originally started as a mini-project with SQLite and open registration, it has since been hardened with persistent attachment storage options, PostgreSQL (`pg8000`) support, disabled public self-registration, admin-managed student and staff provisioning (single & bulk), multi-identifier login, admin password resets with audit history, `invalid` complaint flagging, campus map/GPS coordinate pinning with staff Google Maps navigation, and Firebase Cloud Messaging (FCM) web push notifications.

---

## 2. Current Technology Stack

- **Backend:** Python, FastAPI `0.111.0`, SQLAlchemy `>=2.0.35`, Alembic `1.13.1`, `pg8000==1.31.2`, `scramp==1.4.18`, `passlib[bcrypt]==1.7.4`, `bcrypt==4.0.1`, `python-jose[cryptography]==3.3.0`, `pillow>=11.0.0`, `boto3>=1.35.0`, `firebase-admin==7.8.0`.
- **Frontend:** React `^19.2.8`, React Router `^7.18.2`, Vite `^8.2.0`, Tailwind CSS `^4.3.3`, Lucide React `^1.33.0`, `firebase` `^13.4.0`, `oxlint` `^1.75.0`.
- **Databases:** SQLite (`sqlite:///./campusfix.db`) for local development/tests; PostgreSQL (`postgresql+pg8000://`) for production.

---

## 3. Important Architectural & Security Decisions

1. **Public Self-Registration Disabled:** `POST /api/v1/auth/register` returns `HTTP 403 Forbidden`, `/register` is unrouted in `App.jsx`, and the register link is removed from `Login.jsx`.
2. **Admin-Managed Onboarding & Multi-Identifier Login:**
   - Admins create/bulk-import/activate/deactivate both Staff (`/api/v1/admin/staff*`) and Students (`/api/v1/admin/students*`).
   - `POST /api/v1/auth/login` resolves `email` (case-insensitive), `student_id` (case-insensitive), `employee_id` (case-insensitive), or normalized `whatsapp_number` (mobile).
   - `require_password_changed` in `deps.py` and `ProtectedRoute.jsx` enforce forced password rotation (`must_change_password=True`) for both `staff` and `student` accounts.
3. **Admin Password Reset & Audit Trail:**
   - `POST /api/v1/admin/users/{user_id}/reset-password` supports `generate` (16-char one-time temp password) and `manual` (`8..100` chars) modes for `student` and `staff` targets (`403` for `admin`), writing immutable `PasswordResetAudit` rows viewable at `GET /api/v1/admin/users/{user_id}/password-reset-history`.
4. **Location Pinning & Staff Navigation:**
   - `complaints` table has nullable `latitude` and `longitude` (`b9c0d1e2f3a4`), validated as paired finite coordinates while preserving manual building/room `location` text.
   - `CampusMapPicker.jsx` supports interactive map pinning and browser GPS; `staff/ComplaintDetails.jsx` renders a Google Maps **Get Directions** link for assigned staff.
5. **FCM Web Push Notifications:**
   - Explicit opt-in via `PushNotificationCard.jsx` (`POST /api/v1/notifications/fcm-tokens`), data-only multicast via `firebase-admin` (`fcm_service.py`), automatic `UnregisteredError` deactivation, and account-switch/logout protections (`POST /api/v1/notifications/fcm-tokens/unregister`, deferred sync during `must_change_password`).
   - Gated by `FCM_ENABLED` (default `false`); requires Firebase service-account credentials and `VITE_FIREBASE_*` env vars to be active in production.
6. **Hardened Uploads & Pluggable Storage:** Uploads are bounded to 5 MB, verified via magic bytes + Pillow re-encoding (stripping metadata), and served only to the owning student, assigned staff, or admin via `GET /api/v1/upload/files/{object_id}`. `STORAGE_BACKEND=local` is blocked when `RENDER` env var is set.
7. **Data Isolation:** Unauthorized student/staff complaint lookups return `404` rather than `403`.

---

## 4. Recent Development History (Git Log)

- `89675da` — feat: add staff onboarding, activation, priority management, and disable public registration
- `0384ccd` — Fix CORS origins, API base URL normalization, and login null checks
- `9ffd02f` — Add Vercel SPA rewrite and harden Add Student flow
- `557190e` — Add WhatsApp webhook notifications and whatsapp_number migration
- `c5c3f23` — feat: add FCM push notifications and admin password management
- `289de47` — fix: resolve Vercel Login build failure
- `c57b0a8` — feat: add show and copy password controls to admin reset modal
- `6d2035c` — fix: normalize login email and defer FCM sync during password change
- `3eb8353` — fix: correct forced password change flow
- `8502851` — feat: support student and staff multi-identifier login
- `5b25824` — feat: add complaint location and staff map navigation *(latest pushed commit)*

---

## 5. Current Git & Database Migration State

- **GitHub Remote:** `https://github.com/saurabh-9528/Campus-Fix.git`
- **Current Branch:** `main` (pushed at `5b2582452d3463b821fa0b405441072b6672d2d9`; local working tree also contains uncommitted frontend UI redesign changes outside documentation).
- **Alembic Head Revision:** `b9c0d1e2f3a4` (`add_complaint_coordinates`, `down_revision = 'a8b9c0d1e2f3'`, 15 migrations total).
- **Local Verification Status (2026-11-30):**
  - Backend `backend/tests/`: **199 tests across 25 test files** exist in the repo. (Note: running `python -m pytest -q` in the current local shell without a backend virtualenv failed collection because `firebase_admin` is not installed in the global Python environment.)
  - Frontend `npm run lint` (`oxlint`): passed (`0` errors, `17` warnings).

---

## 6. Known Limitations & Pending Work

- **Production Deployment Qualification (`NOT CONFIRMED`):** Commit `5b2582452d3463b821fa0b405441072b6672d2d9` (location feature) has been committed and pushed, **however production Supabase migration `b9c0d1e2f3a4` and Render/Vercel redeployment have NOT been confirmed.** Do not claim the location feature is live in production.
- **FCM Production Readiness (`CONFIG-DEPENDENT`):** `FCM_ENABLED` defaults to `false`. Production push delivery requires setting `FCM_ENABLED=true`, providing `FIREBASE_CREDENTIALS_JSON` or `FIREBASE_CREDENTIALS_PATH` on the backend, and configuring `VITE_FIREBASE_*` variables on the frontend.
- **Regular Password Minimum Length (`PARTIALLY IMPLEMENTED`):** Mandatory 8-character password validation is enforced in `staff_bootstrap.py`, admin user creation/reset, and `must_change_password` rotation, but regular non-forced password changes (`must_change_password=False`) via `POST /api/v1/auth/change-password` still lack universal `>= 8`-character enforcement.
- **Login Rate Limiting & Lockout (`NOT IMPLEMENTED`):** `POST /api/v1/auth/login` does not currently implement rate limiting or brute-force account lockout.
- **Institutional SSO (`NOT IMPLEMENTED`):** No OAuth/SAML SSO integration exists.
- **Unused Legacy File:** `frontend/src/pages/auth/Register.jsx` still exists on disk even though `/register` is unrouted in `App.jsx`.
- **No Server-Side Pagination on Student/Staff Complaint Lists:** Student and staff complaint list endpoints return all matching records; admin list supports `limit` but not `skip`/cursor.

---

## 7. Instructions for Future AI Coding Sessions

1. **Read `DOCUMENT/` First:** Start by reviewing `MEMORY.MD`, `RULES.MD`, and `TASK.MD` before planning changes.
2. **Respect Strict Production Boundaries:** Never run migrations, connect to production DB, create real accounts, or deploy unless explicitly instructed.
3. **Environment Setup for Local Backend Tests:** Running `pytest` in `backend/` requires `SECRET_KEY` set in the environment and `backend/requirements.txt` (including `firebase-admin`) + `pytest` installed in the active Python environment.
4. **Verify Before Reporting:** Always run `git diff --check`, `pytest`, `npm run lint`, and `npm run build` after code changes and report only observed outputs.
