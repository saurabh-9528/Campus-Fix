# CampusFix — Product Requirements Document (PRD)

**Status:** Active Master Reference  
**Source of Truth:** CampusFix Repository (`main` branch, commit `5b25824`)
**Last Verified:** 2026-11-30

---

## 1. Project Vision & Objectives

**Vision:** Provide a reliable, transparent, role-isolated web platform for reporting, triaging, locating, resolving, and auditing campus facility and maintenance issues.

**Core Objectives:**
- **Streamline Issue Reporting (`IMPLEMENTED`):** Enable students to submit structured maintenance complaints with category, location text, optional campus map/GPS coordinates (`latitude`, `longitude`), priority, and optional image evidence.
- **Controlled Access & Admin-Managed Onboarding (`IMPLEMENTED`):** Enforce administrator-managed student and staff provisioning (single or bulk CSV/JSON), disabled public self-registration, multi-identifier login (email, Student/Employee ID, or mobile number), pending-activation gating for staff, admin-initiated password resets with audit history, and mandatory password rotation when `must_change_password` is set.
- **Clear Accountability & Lifecycle (`IMPLEMENTED`):** Track every complaint through a strict state machine (`submitted` -> `assigned` -> `in_progress` -> `resolved` -> `closed`, plus `invalid` for invalid/not-found reports) with an immutable audit trail (`complaint_history`) and repeat-offender tracking (`invalid_complaint_count`).
- **Accurate Field Navigation (`IMPLEMENTED`):** Preserve building/room location text alongside validated `latitude`/`longitude` coordinates so assigned staff can open Google Maps directions directly to the reported issue.
- **Operational Visibility & Alerts (`IMPLEMENTED` / `CONFIG-DEPENDENT`):** Provide role-scoped dashboards, analytics (status, category, priority, trends, staff workload, ratings), in-app notifications, and opt-in Firebase Cloud Messaging (FCM) web push notifications (requiring `FCM_ENABLED=true` and Firebase credentials in deployment).
- **Production-Safe Persistence (`IMPLEMENTED`):** Support PostgreSQL-backed relational data and configurable persistent attachment storage (`local`, `db`, `disk`, `s3`) without relying on ephemeral container filesystems.

---

## 2. Problem Statement

Campus maintenance requests submitted via ad-hoc channels (email, paper forms, or messaging apps) suffer from:
1. Lack of structured metadata (category, building/room location, exact map coordinates, urgency, photo evidence).
2. No single source of truth for assignment, progress, field verification, or resolution accountability.
3. No student visibility into ticket status, verification/resolution notes, or timeline history.
4. Security risks when unverified users can self-register, share unrotated default passwords, or lack audit trails for administrative password resets.

CampusFix solves these problems with a centralized FastAPI + React application enforcing role-based access control (RBAC), explicit state transitions, coordinate-aware field navigation, and auditable history.

---

## 3. Target Users & Roles

| Role (`RoleEnum`) | Primary Responsibilities | Portal Route Prefix | Account Provisioning Status |
| :--- | :--- | :--- | :--- |
| **Student** (`student`) | Submit complaints with map/GPS pin and optional photo, track status/timeline, submit feedback & close resolved complaints, opt in to push notifications. | `/student/*` | `IMPLEMENTED` (Public registration disabled; provisioned by Admin via `/admin/students` single/bulk API & UI with `student_id` and optional `whatsapp_number`). |
| **Staff** (`staff`) | View assigned complaints and pinned coordinates (with Google Maps directions), transition `assigned` -> `in_progress` -> `resolved` or `invalid` with mandatory note, rotate temporary password on first login/reset. | `/staff/*` | `IMPLEMENTED` (Provisioned via Admin UI/API `/admin/staff` single/bulk or CLI `backend/staff_bootstrap.py` as `pending_activation`, activated by Admin). |
| **Admin** (`admin`) | Triage all complaints, assign/reassign/unassign/bulk-assign active staff, bulk-update status, update priority, manage student & staff accounts (create, bulk import, activate/deactivate, reset passwords + view audit history), view analytics & workload. | `/admin/*` | `IMPLEMENTED` (CLI bootstrap via `backend/admin_bootstrap.py` using `ADMIN_EMAIL` / `ADMIN_PASSWORD`). |

---

## 4. Functional Requirements

### 4.1 Authentication & Account Lifecycle
- **FR-1.1 (`IMPLEMENTED`):** Users authenticate via `POST /api/v1/auth/login` accepting `identifier` (or legacy `email`) and `password`, returning a JWT bearer token (`TokenResponse`).
  - If `@` is present, login resolves case-insensitively by `email`.
  - Otherwise, login resolves `student` by `student_id` (case-insensitive), `staff` by `employee_id` (case-insensitive), or `student`/`staff` by normalized mobile number (`whatsapp_number`). Ambiguous matches are rejected (`401`).
  - Admin accounts authenticate via email.
- **FR-1.2 (`IMPLEMENTED`):** Public self-registration (`POST /api/v1/auth/register` and `/register` frontend route) is disabled (`HTTP 403 Forbidden` on backend; `/register` unrouted in `frontend/src/App.jsx` and link removed from `Login.jsx`).
- **FR-1.3 (`IMPLEMENTED`):** Users with `is_active = False` or `account_status != "active"` are blocked from logging in and from all authenticated API requests (`HTTP 403 Forbidden`; returns `"Account is pending activation"` when `account_status == "pending_activation"`).
- **FR-1.4 (`IMPLEMENTED`):** Staff accounts created via `staff_bootstrap.py` start with `is_active=False`, `account_status="pending_activation"`, `must_change_password=True`, and require `employee_id` and `department`. Staff created via Admin UI/API can start as `active` or `pending_activation`, always with `must_change_password=True`.
- **FR-1.5 (`IMPLEMENTED`):** On login with `must_change_password=True`, both **Staff** and **Student** users are redirected to `/staff/change-password` or `/student/change-password` (`ProtectedRoute.jsx`) and blocked from protected domain APIs (`require_password_changed` in `backend/api/deps.py`) until they complete `POST /api/v1/auth/change-password` with a new password (`>= 8` chars, `<= 100` chars, different from temporary password). FCM token sync is deferred until `must_change_password` is cleared.
- **FR-1.6 (`IMPLEMENTED`):** Admins can reset student and staff passwords via `POST /api/v1/admin/users/{user_id}/reset-password` (refuses `admin` targets with `HTTP 403`), choosing `mode="generate"` (16-char cryptographically random one-time temporary password) or `mode="manual"` (`8..100` chars), `must_change_password` (default `true`), and optional `reason`. Every reset writes an immutable `PasswordResetAudit` record viewable via `GET /api/v1/admin/users/{user_id}/password-reset-history`.
- **FR-1.7 (`PARTIALLY IMPLEMENTED`):** Authenticated users can view (`GET /api/v1/auth/me`) and update (`PATCH /api/v1/auth/me`) `full_name` and change their password (`POST /api/v1/auth/change-password`). In the UI (`Profile.jsx`), only Admins have editable profile/password controls; Student and Staff profiles are read-only/admin-managed. Note: regular password changes (`must_change_password=False`) currently check non-empty/non-whitespace and `<= 100` chars (`PasswordChange` schema) rather than universal `>= 8` chars.

### 4.2 Complaint Management & Location Pinning (Student)
- **FR-2.1 (`IMPLEMENTED`):** Students create complaints (`POST /api/v1/complaints/student/`) with `title`, `description`, `category` (`electrical`, `cleaning`, `internet`, `furniture`, `classroom_equipment`, `water`, `other`), `location` text, optional `latitude` (`-90..90`) and `longitude` (`-180..180`) (both required together or neither), `priority` (`low`, `medium`, `high`, `critical`, default `medium`), and optional `image_url`.
- **FR-2.2 (`IMPLEMENTED`):** In `NewComplaint.jsx`, students can select quick-zone chips (`Hostel Block`, `Academic Block`, `Library`, `Cafeteria`, `Sports Complex`), type room/floor details in `location`, and toggle `CampusMapPicker` to pin a campus location or use browser GPS (`Use Current Location`), preserving manual building/room text while attaching `latitude`/`longitude`.
- **FR-2.3 (`IMPLEMENTED`):** Students can list their own complaints (`GET /api/v1/complaints/student/`) filtered by `status`, `category`, and `priority`, ordered newest first, with frontend search (`#ID`, title, location), synced status tabs (`All`, `Pending`, `In Progress`, `Resolved`, `Invalid / Not Found`), and stage progress indicators.
- **FR-2.4 (`IMPLEMENTED`):** Students can view details (`GET /api/v1/complaints/student/{id}`) and activity history (`GET /api/v1/complaints/student/{id}/history`) only for complaints they own (`HTTP 404` otherwise).
- **FR-2.5 (`IMPLEMENTED`):** Students can submit feedback (`POST /api/v1/complaints/student/{id}/feedback` with `rating` 1–5 and optional `comment`) only when complaint status is `resolved` and no feedback exists yet. Submitting feedback automatically transitions the complaint to `closed` and records a `closed` history event.

### 4.3 Staff Workflow & Field Navigation
- **FR-3.1 (`IMPLEMENTED`):** Active staff who have completed password rotation can list complaints assigned to them (`GET /api/v1/staff/complaints`) with optional `status`, `category`, and `priority` filters.
- **FR-3.2 (`IMPLEMENTED`):** Staff can view details (`GET /api/v1/staff/complaints/{id}`) and history (`GET /api/v1/staff/complaints/{id}/history`) only for complaints assigned to them (`404` otherwise).
- **FR-3.3 (`IMPLEMENTED`):** When a complaint has valid `latitude` and `longitude`, assigned staff see a `Pinned Location` card with coordinates and a **Get Directions** link (`https://www.google.com/maps/dir/?api=1&destination={lat},{lng}`) on `/staff/complaints/{id}`, and a `Pin attached` badge on `/staff/dashboard`.
- **FR-3.4 (`IMPLEMENTED`):** Staff can update complaint status (`PATCH /api/v1/staff/complaints/{id}/status`) strictly following:
  - `assigned` -> `in_progress`
  - `in_progress` -> `resolved` (requires non-empty `resolution_note` `<= 1000` chars)
  - `assigned` or `in_progress` -> `invalid` (`Invalid / Not Found`, requires non-empty `resolution_note` `<= 1000` chars)

### 4.4 Admin Operations, Account Management & Analytics
- **FR-4.1 (`IMPLEMENTED`):** Admins can list all complaints (`GET /api/v1/admin/complaints`) with `status`, `category`, `priority`, and `limit` parameters, including `invalid_complaint_count` per student (flagged in UI when `>= 2`), CSV export, and slide-over detail drawer.
- **FR-4.2 (`IMPLEMENTED`):** Admins can assign, reassign, or unassign single complaints (`PATCH /api/v1/admin/complaints/{id}/assign`) or bulk-assign up to 100 complaints (`PATCH /api/v1/admin/complaints/bulk/assign`). Only active staff (`is_active=True` and `account_status == "active"`) can be assigned. Assigning a `submitted` complaint transitions it to `assigned` and preserves `latitude`/`longitude` coordinates. `resolved`, `closed`, and `invalid` complaints cannot be assigned/unassigned.
- **FR-4.3 (`IMPLEMENTED`):** Admins can update single or bulk complaint status (`PATCH /api/v1/admin/complaints/{id}/status`, `PATCH /api/v1/admin/complaints/bulk/status`) and complaint priority (`PATCH /api/v1/admin/complaints/{id}/priority` for non-resolved/non-closed complaints).
- **FR-4.4 (`IMPLEMENTED`):** Admins can list, create (single & bulk up to 200), activate (`pending_activation`), and activate/deactivate both Staff (`/api/v1/admin/staff*`) and Students (`/api/v1/admin/students*`). Admins cannot deactivate their own account.
- **FR-4.5 (`IMPLEMENTED`):** Admins can view analytics (`GET /api/v1/admin/analytics`) including `total_complaints`, `status_distribution`, `category_distribution`, `priority_distribution`, `average_feedback_rating`, `average_resolution_hours`, 30-day `daily_trend`, 8-week `weekly_trend`, and `staff_workload` (active `assigned`/`in_progress` count per active staff).

### 4.5 Attachments & Notifications (In-App, Push & Webhook)
- **FR-5.1 (`IMPLEMENTED`):** Authenticated users can upload JPEG, PNG, or WebP images up to 5 MB (`POST /api/v1/upload/`). Images are validated by magic bytes and Pillow re-encoding (stripping EXIF/metadata and blocking `> 25 MP` decompression bombs).
- **FR-5.2 (`IMPLEMENTED`):** Uploaded files are served via `GET /api/v1/upload/files/{object_id}` only to the complaint's student owner, the assigned staff member, or an admin.
- **FR-5.3 (`IMPLEMENTED`):** In-app notifications are generated on submission, assignment, in-progress, resolution/invalid marking, and closure, and exposed via `GET /api/v1/notifications/`, `GET /api/v1/notifications/unread-count`, `PATCH /api/v1/notifications/{id}/read`, and `PATCH /api/v1/notifications/read-all` (polled every 60s by `NotificationDropdown.jsx`).
- **FR-5.4 (`IMPLEMENTED` / `CONFIG-DEPENDENT`):** Web push notifications via Firebase Cloud Messaging (FCM):
  - Users explicitly opt in via `PushNotificationCard` on their Profile page (`usePushNotifications.js`), which registers `/firebase-messaging-sw.js` and calls `POST /api/v1/notifications/fcm-tokens`.
  - Logout and account-switch protections deactivate/unregister tokens (`POST /api/v1/notifications/fcm-tokens/unregister`) and guard against cross-user token leakage.
  - Backend dispatches data-only FCM multicast messages in background tasks on `complaint_submitted` (to active admins), `complaint_assigned` (to assigned staff and student), and `complaint_status_changed` (to student, plus active admins on `resolved`/`invalid`).
  - **Pending Production Configuration:** `FCM_ENABLED` defaults to `false`; production push delivery requires setting `FCM_ENABLED=true`, providing `FIREBASE_CREDENTIALS_JSON` or `FIREBASE_CREDENTIALS_PATH`, and configuring `VITE_FIREBASE_*` variables in the frontend environment.
- **FR-5.5 (`IMPLEMENTED` / `OPTIONAL`):** Optional WhatsApp webhook dispatch (`services/whatsapp_notifier.py`) sends `complaint.created` and `complaint.assigned` payloads when `WHATSAPP_WEBHOOK_URL` is configured (safe no-op otherwise).

---

## 5. Non-Functional Requirements

- **Security (`IMPLEMENTED`):** Bcrypt password hashing (`passlib`), HS256 JWT tokens (`ACCESS_TOKEN_EXPIRE_MINUTES = 10080`, 7 days), HTTP security headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`), strict CORS origin handling, magic-byte + Pillow image sanitization, and path-traversal-safe `object_id` validation.
- **Data Isolation (`IMPLEMENTED`):** Students and staff receive `HTTP 404` when requesting complaints outside their ownership/assignment; coordinates are only exposed on complaints the user is authorized to view.
- **Persistence (`IMPLEMENTED`):** Alembic-managed schema migrations (`15` revisions, head `b9c0d1e2f3a4`); PostgreSQL (`pg8000`) support for production and SQLite for local development/testing.
- **Usability & Responsiveness (`IMPLEMENTED`):** Responsive sidebar drawer on mobile, desktop table + mobile card layouts in complaint lists/dashboards, PWA manifest (`manifest.webmanifest`), inline loading spinners and alert banners.
- **Performance (`PARTIALLY IMPLEMENTED`):** Unread notification polling runs every 60 seconds (`NotificationDropdown.jsx`), supplemented by foreground FCM messages when enabled. Pagination (`skip`/`limit`) exists on notifications, while student/staff complaint list endpoints return full filtered lists (admin list supports optional `limit`).

---

## 6. Complete Feature Catalogue

| Feature | Status | Key Backend / Frontend References |
| :--- | :--- | :--- |
| Multi-Identifier JWT Auth & Profile | `IMPLEMENTED` | `backend/api/routers/auth.py`, `frontend/src/context/AuthContext.jsx` |
| Disabled Public Self-Registration | `IMPLEMENTED` | `POST /api/v1/auth/register` (403), `frontend/src/App.jsx`, `Login.jsx` |
| Admin CLI Bootstrap & Staff CLI Bootstrap | `IMPLEMENTED` | `backend/admin_bootstrap.py`, `backend/staff_bootstrap.py` |
| Admin Student & Staff CRUD + Bulk Import | `IMPLEMENTED` | `backend/api/routers/admin.py`, `StudentList.jsx`, `StaffList.jsx`, `UserFormModal.jsx` |
| Admin Password Reset & Audit History | `IMPLEMENTED` | `backend/models/password_reset_audit.py`, `ResetPasswordModal.jsx` |
| Mandatory Password Change (Staff & Student) | `IMPLEMENTED` | `backend/api/deps.py`, `ProtectedRoute.jsx`, `ChangePassword.jsx` |
| Student Complaint Submission & Tracking | `IMPLEMENTED` | `backend/api/routers/complaints.py`, `frontend/src/pages/student/*` |
| Campus Map Pinning & GPS Coordinates | `IMPLEMENTED` | `backend/alembic/versions/b9c0d1e2f3a4_*`, `CampusMapPicker.jsx` |
| Staff Google Maps Navigation | `IMPLEMENTED` | `frontend/src/pages/staff/ComplaintDetails.jsx`, `staff/Dashboard.jsx` |
| Complaint Priority & Bulk Operations | `IMPLEMENTED` | `backend/api/routers/admin.py`, `PriorityBadge.jsx`, `admin/ComplaintList.jsx` |
| Staff State Machine (`resolved` & `invalid`) | `IMPLEMENTED` | `backend/api/routers/staff.py`, `frontend/src/pages/staff/ComplaintDetails.jsx` |
| Anti-Prank Repeat-Offender Flagging | `IMPLEMENTED` | `invalid_complaint_count` in `admin.py`, `admin/ComplaintList.jsx`, `StudentList.jsx` |
| Student Feedback & Ticket Closure | `IMPLEMENTED` | `POST /api/v1/complaints/student/{id}/feedback` |
| Activity Audit Timeline | `IMPLEMENTED` | `backend/models/history.py`, `frontend/src/components/ui/ActivityTimeline.jsx` |
| Secure Image Upload & Storage Backends | `IMPLEMENTED` | `backend/api/routers/upload.py`, `backend/services/storage_service.py` |
| In-App Notifications (Polling) | `IMPLEMENTED` | `backend/api/routers/notifications.py`, `NotificationDropdown.jsx` |
| FCM Web Push Notifications | `IMPLEMENTED` (`CONFIG-DEPENDENT`) | `fcm_service.py`, `fcm_token_service.py`, `firebase.js`, `firebase-messaging-sw.js` |
| Optional WhatsApp Webhook Notifications | `IMPLEMENTED` (`OPTIONAL`) | `backend/services/whatsapp_notifier.py` |
| Institutional SSO (Google/Microsoft/SAML) | `NOT IMPLEMENTED` | No OAuth/SAML provider integration exists |

---

## 7. User Journeys

1. **Admin-Managed Onboarding & Forced Password Change:**
   Admin creates a Staff or Student account via `/admin/staff` or `/admin/students` (or bulk CSV import / `staff_bootstrap.py`). If `pending_activation`, Admin activates the Staff account. On first login at `/login` (using email, Student/Employee ID, or mobile number), if `must_change_password=True`, the user is redirected to `/staff/change-password` or `/student/change-password` to set a new password (`>= 8` chars) before accessing their portal or syncing FCM push tokens.
2. **End-to-End Complaint Lifecycle with Location & Push:**
   Student logs in -> Creates complaint at `/student/complaints/new`, selecting a quick-zone chip, entering room/building `location`, optionally pinning campus coordinates or GPS via `CampusMapPicker`, and optionally uploading an image -> Active Admins receive in-app + FCM push notification -> Admin triages at `/admin/complaints`, optionally adjusts priority, and assigns (or bulk-assigns) active Staff (preserving coordinates) -> Assigned Staff receives notification, sees `Pin attached` on `/staff/dashboard`, opens **Get Directions** on `/staff/complaints/:id` to navigate via Google Maps, clicks **Start Working** (`in_progress`), and marks **Resolved** or **Invalid / Not Found** with a mandatory note -> Student reviews the note and, if `resolved`, submits a 1–5 star rating + comment to close the ticket (`closed`).

---

## 8. Business Rules

1. **Strict State Transitions:** `submitted` -> `assigned` (admin) -> `in_progress` (assigned staff) -> `resolved` or `invalid` (assigned staff, note required) -> `closed` (student feedback from `resolved`).
2. **Terminal State Immutability:** `resolved`, `closed`, and `invalid` complaints cannot be assigned or unassigned; `resolved` and `closed` complaints cannot have their priority changed.
3. **Coordinate Pairing:** `latitude` and `longitude` must either both be provided (`-90..90`, `-180..180`, finite) or both omitted (`null`).
4. **One Feedback Per Complaint:** Enforced by `Feedback.complaint_id` `unique=True` constraint and router check.
5. **Password Reset Scope:** Admins can reset passwords for `student` and `staff` accounts only (`admin` targets return `403`), and every reset is logged to `password_reset_audits`.
6. **Render Production Storage Guard:** `STORAGE_BACKEND=local` raises `StorageConfigurationError` when `RENDER` env var is set.

---

## 9. Acceptance Criteria & Verification Baseline

- Backend test suite comprises **199 test cases across 25 test files** in `backend/tests/` (requires Python environment with `backend/requirements.txt` including `firebase-admin` and `SECRET_KEY` set).
- Frontend linter (`npm run lint` via `oxlint`) passes with `0` errors; production build uses `npm run build` (`vite build`).
- Public registration returns `403 Forbidden`; inactive/pending users cannot obtain tokens or access protected routes.
- Staff/students with `must_change_password=True` cannot access protected domain endpoints until password rotation succeeds.

---

## 10. Future Scope (`PLANNED` / `NOT IMPLEMENTED`)

- **Institutional SSO:** Google/Microsoft/SAML single sign-on integration.
- **Universal Password Policy:** Enforce `>= 8` characters on non-forced (`must_change_password=False`) password changes.
- **Login Rate Limiting & Lockout:** Brute-force protection on `POST /api/v1/auth/login`.
- **Server-Side Pagination & Search:** Cursor/offset pagination and full-text search on student/staff/admin complaint list endpoints.
- **Production Confirmation:** Confirm execution of Alembic migration `b9c0d1e2f3a4` on production Supabase/PostgreSQL and verify Render/Vercel deployment + `FCM_ENABLED=true` configuration.
