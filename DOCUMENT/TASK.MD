# CampusFix — Project Roadmap & Task Tracker

**Status:** Active Master Reference  
**Source of Truth:** CampusFix Repository (`main` branch, commit `5b25824`)
**Last Verified:** 2026-11-30

---

## 1. Phase Summary

| Phase | Scope | Status | Completion Criteria |
| :--- | :--- | :--- | :--- |
| **Phase 1: Core Auth & RBAC** | User model, JWT auth, role dependencies, profile/password | `IMPLEMENTED` | Login, `/me`, `/change-password`, role guards, `test_auth.py` & `test_profile.py` |
| **Phase 2: Complaint Lifecycle & History** | Student complaints, Admin assignment, Staff state machine, audit trail | `IMPLEMENTED` | Full `submitted -> closed` flow + `ComplaintHistory` verified by tests |
| **Phase 3: Feedback, Analytics & Notifications** | Student ratings, Admin analytics/workload/trends, DB notifications + polling | `IMPLEMENTED` | `test_feedback.py`, `test_admin.py`, `test_notifications.py` |
| **Phase 4: Secure Uploads & Persistent Storage** | Magic-byte/Pillow sanitization, `local`/`db`/`disk`/`s3` backends | `IMPLEMENTED` | `test_upload.py`, `test_storage_service.py`, `test_config.py` |
| **Phase 5: Onboarding, Account Lifecycle & Triage** | Staff/Student CRUD & bulk import, multi-identifier login, admin password reset + audit, `invalid` status, bulk triage | `IMPLEMENTED` | Migrations `b8e2f4c19a30`..`a8b9c0d1e2f3`, `test_admin_users.py`, `test_admin_password_reset.py`, `test_password_reset_audit_phase2.py` |
| **Phase 6: Push Notifications (FCM) & Webhook** | `fcm_tokens` table, `firebase-admin` multicast, service worker, opt-in UI, optional WhatsApp webhook | `IMPLEMENTED` (`CONFIG-DEPENDENT`) | `test_fcm_*.py`, `test_whatsapp_notifications.py`; requires `FCM_ENABLED=true` + Firebase creds in prod |
| **Phase 7: Location Pinning & Staff Navigation** | `latitude`/`longitude` columns (`b9c0d1e2f3a4`), `CampusMapPicker`, GPS, Google Maps directions | `IMPLEMENTED` (`LOCAL / PUSHED`) | Committed at `5b25824`, `test_complaint_coordinates.py`; prod migration/deploy NOT confirmed |
| **Phase 8: Production Rollout & Operational Verification** | Apply Alembic head `b9c0d1e2f3a4` on prod DB, confirm Render/Vercel deploy, configure `FCM_ENABLED` | `PENDING` (`NEEDS VERIFICATION`) | Production DB at `b9c0d1e2f3a4`, Render/Vercel live, end-to-end smoke test |
| **Phase 9: Security Hardening & Scale Enhancements** | Login rate limiting, universal 8-char password change, pagination, SSO, legacy file cleanup | `NOT IMPLEMENTED` | Approved design, implementation, tests, and docs updated |

---

## 2. Detailed Module-Wise Tasks

### 2.1 Backend (`backend/`)
- [x] **Auth, Multi-Identifier Login & Password Management (`IMPLEMENTED`):**
  - Disable public `POST /api/v1/auth/register` (`403 Forbidden`).
  - Support login via email, `student_id`, `employee_id`, or normalized `whatsapp_number`.
  - Enforce `is_active` and `account_status == "active"` in `login` and `get_current_user`.
  - Enforce `must_change_password` block in `require_password_changed` for both `staff` and `student`.
  - Implement Admin password reset (`manual` / `generate`) and `PasswordResetAudit` (`a8b9c0d1e2f3`).
- [x] **Admin Account & Triage Operations (`IMPLEMENTED`):**
  - Staff & Student single/bulk creation (`POST /admin/staff*`, `POST /admin/students*`), activation, and activate/deactivate (`PATCH .../status`).
  - Bulk complaint assignment (`PATCH /admin/complaints/bulk/assign`) and bulk status updates (`PATCH /admin/complaints/bulk/status`).
  - `invalid` complaint status (`d4e5f6a7b8c9`) and per-student `invalid_complaint_count`.
  - Analytics with `daily_trend`, `weekly_trend`, `priority_distribution`, `average_resolution_hours`, and `staff_workload`.
- [x] **Location & Staff Navigation (`IMPLEMENTED`):**
  - Add nullable `latitude`/`longitude` (`b9c0d1e2f3a4`) with paired finite coordinate validation.
  - Expose coordinates to authorized student/assigned staff/admin responses.
- [x] **Notifications (`IMPLEMENTED` / `CONFIG-DEPENDENT`):**
  - In-app notifications + `fcm_tokens` (`f6a7b8c9d0e1`), `fcm_service.py`, `fcm_token_service.py`, and optional `whatsapp_notifier.py`.
- [ ] **Security & Scale Backlog (`NOT IMPLEMENTED`):**
  - Add login rate limiting / brute-force lockout on `POST /api/v1/auth/login`.
  - Enforce `>= 8` characters on non-forced (`must_change_password=False`) password changes.
  - Add `skip`/`limit` pagination to student/staff/admin complaint list endpoints.
  - Consider institutional SSO (Google/Microsoft/SAML) if required.

### 2.2 Frontend (`frontend/`)
- [x] **Auth, Routing & Forced Password Change (`IMPLEMENTED`):**
  - Unroute `/register` in `App.jsx`; multi-identifier `Login.jsx`; forced change-password routes for both `staff` and `student`.
- [x] **Location & Staff Navigation (`IMPLEMENTED`):**
  - `CampusMapPicker.jsx` (click-to-pin, GPS, reset) + quick-zone chips in `NewComplaint.jsx`.
  - `Pin attached` badge on `staff/Dashboard.jsx` and Google Maps **Get Directions** link on `staff/ComplaintDetails.jsx` and `admin/ComplaintDetails.jsx`.
- [x] **Push Notifications (`IMPLEMENTED` / `CONFIG-DEPENDENT`):**
  - `firebase-messaging-sw.js`, `src/lib/firebase.js`, `usePushNotifications.js`, `PushNotificationCard.jsx` (explicit opt-in), foreground updates in `NotificationDropdown.jsx`, and logout/account-switch protections in `AuthContext.jsx`.
- [x] **Admin UI (`IMPLEMENTED`):**
  - `StudentList.jsx`, `StaffList.jsx`, `UserFormModal.jsx` (single + bulk CSV), `ResetPasswordModal.jsx` (show/copy + reset history), `Analytics.jsx`, `ComplaintList.jsx` (bulk actions + repeat-offender badge + drawer).
- [ ] **Cleanup & Accessibility (`NOT IMPLEMENTED`):**
  - Remove or archive unused `frontend/src/pages/auth/Register.jsx`.
  - Resolve remaining `oxlint` warnings (`17` warnings currently).
  - Add `aria-label` attributes consistently to icon-only buttons.

---

## 3. Pending Operational / Deployment Checkpoints (`NEEDS VERIFICATION`)

- [ ] Confirm production Supabase/PostgreSQL Alembic revision (`alembic current`) and apply pending migrations up to `b9c0d1e2f3a4` (`add_complaint_coordinates`) with a backup taken beforehand.
- [ ] Confirm Render backend and Vercel frontend deployments include commit `5b2582452d3463b821fa0b405441072b6672d2d9`.
- [ ] Configure `FCM_ENABLED=true`, `FIREBASE_CREDENTIALS_JSON` (or `FIREBASE_CREDENTIALS_PATH`), and frontend `VITE_FIREBASE_*` variables if enabling web push in production.
- [ ] Run end-to-end smoke test on deployed frontend/backend.
