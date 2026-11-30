# CampusFix — Campus Maintenance & Complaint Management System

CampusFix is a full-stack, multi-role web application for reporting, triaging, locating, resolving, and auditing campus infrastructure and maintenance issues across **Student**, **Staff**, and **Admin** workflows.

- **Live Website:** https://campus-fix-virid.vercel.app/login
- **GitHub Repository:** https://github.com/saurabh-9528/Campus-Fix

> [!NOTE]
> **Deployment Status Qualification:** The campus location and staff navigation feature (Alembic revision `b9c0d1e2f3a4`) has been committed and pushed in commit `5b2582452d3463b821fa0b405441072b6672d2d9`. Execution of migration `b9c0d1e2f3a4` on the production Supabase/PostgreSQL database and Render/Vercel redeployment have **not** been confirmed, so the latest location feature should not be assumed live in production yet.

---

## Problem Statement

Campus maintenance requests submitted via ad-hoc channels (email, paper forms, or messaging apps) suffer from:
1. **Unstructured Reporting:** Missing category, urgency, photo evidence, and exact campus coordinates.
2. **Lack of Accountability:** No centralized assignment, progress state machine, or immutable audit trail.
3. **Limited Visibility:** Students cannot track ticket status or resolution notes, and maintenance staff lack direct map navigation to reported issues.
4. **Access & Credential Risks:** Open self-registration and unrotated default credentials expose internal campus workflows.

---

## Project Objectives

- Provide a structured, role-isolated portal for submitting and tracking campus maintenance complaints.
- Enforce administrator-managed onboarding, disabled public registration, multi-identifier login, and forced temporary password rotation.
- Support accurate campus location pinning (map + GPS) alongside building/room text, with Google Maps navigation for assigned staff.
- Deliver real-time operational visibility through role-based dashboards, analytics, in-app notifications, and opt-in web push notifications (FCM).
- Maintain production-ready persistence with Alembic-migrated PostgreSQL and pluggable attachment storage (`local`, `db`, `disk`, `s3`).

---

## Major Features

### 1. Authentication & Account Management
- **Admin-Managed Accounts:** Public self-registration is disabled (`POST /api/v1/auth/register` returns `403 Forbidden`; `/register` is unrouted). Admins create, bulk-import (CSV/JSON), activate, and deactivate Student and Staff accounts.
- **Multi-Identifier Login:** Students and Staff can sign in using **email**, **Student ID / Employee ID**, or **mobile number** (`whatsapp_number`), while Admins authenticate via **email**.
- **JWT Authentication & Active Gating:** HS256 JWT bearer tokens with per-request database verification of `is_active` and `account_status == "active"`.
- **Admin Password Reset & Audit History:** Admins can reset Student/Staff passwords (`generate` 16-char temporary password or `manual` entry) with `must_change_password` enforcement and immutable `PasswordResetAudit` history.
- **Forced Password Rotation:** Staff and Students with `must_change_password=True` are redirected to `/staff/change-password` or `/student/change-password` and blocked from domain APIs until rotation completes.

### 2. Complaint Management
- **Structured Submission:** Categories (`electrical`, `cleaning`, `internet`, `furniture`, `classroom_equipment`, `water`, `other`), priority (`low`, `medium`, `high`, `critical`), building/room location, and validated image uploads (`JPEG`, `PNG`, `WEBP`, `<= 5 MB`, EXIF stripped).
- **Strict Lifecycle:** `submitted` -> `assigned` -> `in_progress` -> `resolved` -> `closed` (via student 1–5 star feedback), plus `invalid` (`Invalid / Not Found`) for invalid reports.
- **Admin Triage & Bulk Actions:** Single and bulk assignment (up to 100 tickets), bulk status updates, priority management, repeat-offender flagging (`invalid_complaint_count >= 2`), and CSV export.
- **Audit Trail & Secure File Access:** Immutable `ComplaintHistory` timeline and role-authorized attachment serving (`GET /api/v1/upload/files/{object_id}`).

### 3. Location & Staff Navigation
- **Campus Map Pinning & GPS:** Students can toggle `CampusMapPicker` to drop a pin on the campus grid or use browser GPS (`Use Current Location`) while preserving manual building/room `location` text and quick-zone chips (`Hostel Block`, `Academic Block`, `Library`, `Cafeteria`, `Sports Complex`).
- **Validated Coordinates:** Separate nullable `latitude` (`-90..90`) and `longitude` (`-180..180`) fields (Alembic revision `b9c0d1e2f3a4`), enforced as paired finite values.
- **Staff Google Maps Directions:** Admin assignment preserves coordinates; assigned Staff see a `Pin attached` badge on the dashboard and a **Get Directions** Google Maps link (`https://www.google.com/maps/dir/?api=1&destination={lat},{lng}`) on complaint details.

### 4. Push Notifications & Alerts
- **In-App Notifications:** Database-backed notification feed with unread count badge (60s polling) and mark-read/read-all actions.
- **Firebase Cloud Messaging (FCM):**
  - *Implemented:* Explicit user opt-in (`PushNotificationCard` on Profile), service worker (`/firebase-messaging-sw.js`), `fcm_tokens` table with up to 10 active tokens per user, background data-only multicast dispatch (`complaint_submitted` to active admins, `complaint_assigned` to staff + student, `complaint_status_changed` to student + active admins on `resolved`/`invalid`), automatic `UnregisteredError` cleanup, and logout/account-switch protections.
  - *Pending Configuration:* `FCM_ENABLED` defaults to `false`; production push delivery requires setting `FCM_ENABLED=true`, providing Firebase service-account credentials on the backend, and configuring `VITE_FIREBASE_*` variables on the frontend.
- **Optional WhatsApp Webhook:** Safe no-op unless `WHATSAPP_WEBHOOK_URL` is configured.

### 5. Dashboards & Analytics
- **Student Portal:** KPI summary cards, quick-report category links, searchable/filterable ticket list with stage progress indicators.
- **Staff Portal:** Priority-sorted active assignments, `Pin attached` badges, one-click `Start Work`, field resolution / invalid verification forms, and completion summary.
- **Admin Portal:** 5-card KPI strip, Unassigned & Urgent Queue with quick-assign and slide-over detail drawer, `TrendChart` (daily/weekly), `DonutChart` (status/category), `BarList` (priority), and Staff Workload table.

---

## Technology Stack

| Layer | Technologies |
| :--- | :--- |
| **Frontend** | React 19, React Router 7, Vite 8, Tailwind CSS v4, Lucide React, Firebase JS SDK (`firebase ^13.4.0`), `oxlint` |
| **Backend** | Python, FastAPI `0.111.0`, Uvicorn, SQLAlchemy `>=2.0.35`, Alembic `1.13.1`, Pydantic Settings |
| **Database** | SQLite (local development/tests) / PostgreSQL via `pg8000` (production) |
| **Auth & Security** | JWT (`python-jose[cryptography]`), `passlib[bcrypt]`, HTTP security headers, Pillow image sanitization |
| **Storage & Push** | `local`, `db`, `disk`, `s3` (`boto3`) storage backends; `firebase-admin==7.8.0` for FCM |

---

## System Architecture Overview

```mermaid
flowchart LR
    Browser["React SPA (Vite + Tailwind v4 + SW)"] -->|"HTTPS / JSON + Bearer JWT"| API["FastAPI Backend (uvicorn)"]
    API -->|"SQLAlchemy ORM"| DB[("SQLite (Dev) / PostgreSQL (Prod)")]
    API -->|"StorageBackend"| Storage{"STORAGE_BACKEND"}
    Storage -->|"local / disk / db / s3"| Files["Attachment Store"]
    API -->|"firebase-admin (if FCM_ENABLED)"| FCM["Firebase Cloud Messaging"]
    FCM -->|"Data-only Web Push"| Browser
```

For full architectural, schema, and sequence diagrams, see [DOCUMENT/ARCHITECTURE.MD](DOCUMENT/ARCHITECTURE.MD).

---

## User Roles & Permissions

| Role | Access Scope & Key Capabilities |
| :--- | :--- |
| **Student** (`/student/*`) | Create complaints (with optional map/GPS coordinates & image), view own tickets & history, submit post-resolution feedback (`resolved` -> `closed`), opt in to push notifications. |
| **Staff** (`/staff/*`) | View assigned complaints & pinned coordinates, open Google Maps directions, transition `assigned` -> `in_progress` -> `resolved` or `invalid` (note required), opt in to push notifications. |
| **Admin** (`/admin/*`) | View all complaints & analytics, single/bulk assign staff & update status/priority, manage Student & Staff accounts (create, bulk import, activate/deactivate, reset passwords + view audit history). |

---

## Installation & Local Setup

### Prerequisites
- Python 3.11+ (with `pip` and `venv`)
- Node.js 18+ (with `npm`)

### 1. Backend Setup (`backend/`)
```bash
cd backend
python -m venv venv

# Windows:
venv\Scripts\activate
# macOS/Linux:
source venv/bin/activate

pip install -r requirements.txt
cp .env.example .env
# Edit backend/.env and set a strong SECRET_KEY
```

Run database migrations and start the API server:
```bash
python -m alembic upgrade head
uvicorn main:app --reload
```

Optional CLI bootstrapping (from `backend/`):
- **Demo accounts (dev only):** `python create_demo_users.py` (creates `student@campusfix.edu`, `staff@campusfix.edu`, `admin@campusfix.edu` with password `password123`).
- **Admin bootstrap:** Set `ADMIN_EMAIL` and `ADMIN_PASSWORD` in environment and run `python admin_bootstrap.py`.
- **Staff bootstrap:** Run `python staff_bootstrap.py --file <staff.json>` (or env vars) to create `pending_activation` staff accounts.

### 2. Frontend Setup (`frontend/`)
```bash
cd frontend
npm install
cp .env.example .env
npm run dev
```
The frontend dev server runs at `http://localhost:5173`.

---

## Backend Configuration & Environment Variables

Configure `backend/.env` (see `backend/.env.example`; never commit real secrets):

| Variable | Required | Description |
| :--- | :--- | :--- |
| `SECRET_KEY` | Yes | Strong random secret used to sign HS256 JWTs. |
| `FRONTEND_URLS` | Recommended | Comma-separated list of allowed CORS origins. |
| `DATABASE_URL` | Optional | Defaults to `sqlite:///./campusfix.db`. Accepts `postgres://` or `postgresql://` (normalized to `postgresql+pg8000://`). |
| `STORAGE_BACKEND` | Optional | `local` (default; blocked on Render), `db`, `disk`, or `s3`. |
| `PERSISTENT_DISK_PATH` | If `disk` | Absolute path to mounted persistent disk directory. |
| `S3_BUCKET_NAME`, `S3_REGION`, `S3_ENDPOINT_URL`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`, `S3_PREFIX` | If `s3` | S3 / Cloudflare R2 / MinIO object storage configuration. |
| `FCM_ENABLED` | Optional | `false` (default) or `true` to enable Firebase push dispatch. |
| `FIREBASE_CREDENTIALS_JSON` / `FIREBASE_CREDENTIALS_PATH` | If `FCM_ENABLED=true` | Service account JSON string or file path (set exactly one). |
| `FRONTEND_APP_URL` | Optional | Base URL for deep links in external notifications. |
| `WHATSAPP_WEBHOOK_URL`, `WHATSAPP_WEBHOOK_SECRET`, `WHATSAPP_WEBHOOK_TIMEOUT_SECONDS` | Optional | Webhook endpoint and auth secret for optional WhatsApp notifications. |

---

## Frontend Configuration

Configure `frontend/.env` or `frontend/.env.local` (see `frontend/.env.example`):

| Variable | Required | Description |
| :--- | :--- | :--- |
| `VITE_API_URL` | Optional | Backend API base URL (defaults to `http://localhost:8000/api/v1`). |
| `VITE_CAMPUS_LAT`, `VITE_CAMPUS_LNG` | Optional | Default campus center coordinates for `CampusMapPicker` (defaults: `28.545`, `77.1926`). |
| `VITE_FIREBASE_API_KEY`, `VITE_FIREBASE_AUTH_DOMAIN`, `VITE_FIREBASE_PROJECT_ID`, `VITE_FIREBASE_STORAGE_BUCKET`, `VITE_FIREBASE_MESSAGING_SENDER_ID`, `VITE_FIREBASE_APP_ID`, `VITE_FIREBASE_VAPID_KEY` | If FCM enabled | Firebase Web SDK and Web Push VAPID configuration. |

---

## Database & Migration Instructions

CampusFix uses Alembic (`backend/alembic/versions/`) with 15 sequential migrations ending at head `b9c0d1e2f3a4` (`add_complaint_coordinates`).

```bash
cd backend
python -m alembic current
python -m alembic upgrade head
```

---

## API Documentation

When the FastAPI server is running locally:
- **Swagger UI:** `http://127.0.0.1:8000/docs`
- **ReDoc:** `http://127.0.0.1:8000/redoc`

All endpoints are mounted under `/api/v1` (`/auth`, `/complaints/student`, `/staff`, `/admin`, `/upload`, `/notifications`).

---

## Testing Instructions

### Backend (`pytest`)
Requires an active Python environment with `backend/requirements.txt` (including `firebase-admin`) and `pytest` installed, plus `SECRET_KEY` set:
```bash
cd backend
python -m pytest -q
```
The test suite contains 199 tests across 25 files in `backend/tests/`.

### Frontend (`oxlint` & Vite)
```bash
cd frontend
npm run lint
npm run build
```

---

## Deployment Architecture

- **Frontend (Vercel):** Deployed as a Vite SPA (`frontend/vercel.json` configures SPA fallback rewrites and `Service-Worker-Allowed: /` + `no-cache` headers for `/firebase-messaging-sw.js`). Live URL: https://campus-fix-virid.vercel.app/login.
- **Backend & Database (Render + PostgreSQL/Supabase):** FastAPI service connected to PostgreSQL (`pg8000`) with `STORAGE_BACKEND` set to `db`, `disk`, or `s3`.
- **Push Notifications (Firebase):** Requires `FCM_ENABLED=true`, service-account credentials on the backend, and `VITE_FIREBASE_*` variables on Vercel.

---

## Screenshots

### Multi-Identifier Login
![CampusFix Login](img/Login.png)
*Admin-managed sign-in supporting email, Student/Staff ID, or mobile number.*

### Student Dashboard
![CampusFix Dashboard](img/Dashboard.png)
*Role-scoped overview showing complaint KPIs and recent submissions.*

### New Complaint Form
![CampusFix Complaint Form](img/Complain%20FOrm.png)
*Structured maintenance issue reporting with category, location, and priority.*

### My Complaints Tracking
![CampusFix My Complaints](img/My%20Complain.png)
*Student complaint list with status tracking and ticket history.*

---

## Future Enhancements

- Login rate limiting and brute-force account lockout on `POST /api/v1/auth/login`.
- Universal `>= 8`-character validation on non-forced password changes.
- Server-side `skip`/`limit` pagination across student, staff, and admin complaint lists.
- Institutional SSO (Google / Microsoft / SAML).
- Cleanup of the unrouted legacy `frontend/src/pages/auth/Register.jsx` file and remaining `oxlint` warnings.

---

## Project & Documentation Index

- **Repository:** https://github.com/saurabh-9528/Campus-Fix
- **Master Documentation:**
  - [PRD](DOCUMENT/PRD.MD)
  - [System Architecture](DOCUMENT/ARCHITECTURE.MD)
  - [Design System](DOCUMENT/DESIGN.MD)
  - [Engineering & Security Rules](DOCUMENT/RULES.MD)
  - [Project Memory](DOCUMENT/MEMORY.MD)
  - [Roadmap & Task Tracker](DOCUMENT/TASK.MD)
