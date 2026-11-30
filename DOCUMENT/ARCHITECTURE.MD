# CampusFix — System Architecture

**Status:** Active Master Reference  
**Source of Truth:** CampusFix Repository (`main` branch, commit `5b25824`)
**Last Verified:** 2026-11-30

---

## 1. High-Level System Architecture

CampusFix is a decoupled client–server web application consisting of a React Single-Page Application (SPA) frontend (with PWA manifest and Firebase Cloud Messaging service worker) and a FastAPI REST API backend backed by SQLAlchemy + Alembic, a pluggable attachment storage layer, and optional FCM / WhatsApp notification dispatch.

```mermaid
flowchart LR
    Browser["React SPA (Vite + Tailwind v4 + SW)"] -->|"HTTPS / JSON + Bearer JWT"| API["FastAPI Backend (uvicorn)"]
    API -->|"SQLAlchemy ORM"| DB[("SQLite (Dev) / PostgreSQL (Prod)")]
    API -->|"StorageBackend Protocol"| Storage{"STORAGE_BACKEND"}
    Storage -->|"local"| LocalFS["backend/uploads/"]
    Storage -->|"db"| DBBytes["uploaded_files (BYTEA/BLOB)"]
    Storage -->|"disk"| RenderDisk["PERSISTENT_DISK_PATH"]
    Storage -->|"s3"| S3["S3 / Cloudflare R2 (boto3)"]
    API -->|"firebase-admin (if FCM_ENABLED)"| FCM["Firebase Cloud Messaging"]
    FCM -->|"Data-only Web Push"| Browser
    API -->|"httpx (if WHATSAPP_WEBHOOK_URL)"| WA["WhatsApp Webhook"]
```

---

## 2. Technology Stack

| Layer | Technology | Version / Notes (Verified in Repo) |
| :--- | :--- | :--- |
| **Frontend Framework** | React + React Router | `react` `^19.2.8`, `react-router-dom` `^7.18.2` |
| **Frontend Build & Lint** | Vite + Tailwind CSS v4 + oxlint | `vite` `^8.2.0`, `@tailwindcss/vite` `^4.3.3`, `oxlint` `^1.75.0` |
| **Icons & Push SDK** | Lucide React + Firebase JS SDK | `lucide-react` `^1.33.0`, `firebase` `^13.4.0` |
| **Backend Framework** | FastAPI + Uvicorn | `fastapi[all]==0.111.0` (`backend/requirements.txt`) |
| **ORM & Migrations** | SQLAlchemy + Alembic | `sqlalchemy>=2.0.35`, `alembic==1.13.1` |
| **Database Drivers** | SQLite (stdlib) / `pg8000` | `pg8000==1.31.2`, `scramp==1.4.18` |
| **Auth & Crypto** | `python-jose` + `passlib[bcrypt]` | `python-jose[cryptography]==3.3.0`, `passlib[bcrypt]==1.7.4`, `bcrypt==4.0.1` |
| **Image Processing** | Pillow | `pillow>=11.0.0` |
| **Object Storage** | `boto3` | `boto3>=1.35.0` |
| **Push Notifications** | `firebase-admin` | `firebase-admin==7.8.0` |

---

## 3. Module Responsibilities

### 3.1 Backend (`backend/`)
- **`main.py`:** Initializes `FastAPI(title="CampusFix API")`, configures `CORSMiddleware` (merging `settings.cors_origins` with `DEFAULT_CORS_ORIGINS`), adds `add_security_headers` HTTP middleware, mounts 6 routers under `/api/v1/*`, and exposes `GET /`.
- **`core/config.py`:** `pydantic-settings` `Settings` class loading `.env`; normalizes `postgres://` and `postgresql://` URLs to `postgresql+pg8000://`; exposes `cors_origins`, storage config, `FCM_ENABLED`, `FIREBASE_CREDENTIALS_JSON`, `FIREBASE_CREDENTIALS_PATH`, `FRONTEND_APP_URL`, and `WHATSAPP_WEBHOOK_*`.
- **`core/security.py`:** Bcrypt hashing/verification (`CryptContext`) and HS256 JWT creation (`create_access_token`).
- **`db/database.py`:** Creates SQLAlchemy `engine`, `SessionLocal`, `Base`, and `get_db()` dependency.
- **`api/deps.py`:** OAuth2 bearer extraction (`oauth2_scheme`), `get_current_user` (validates JWT, `is_active`, and `account_status == "active"`), `require_password_changed` (blocks `student`/`staff` with `must_change_password=True`), and role guards (`require_admin`, `require_staff`, `require_student`).
- **`api/routers/`:**
  - `auth.py`: Multi-identifier login (`email`, `student_id`, `employee_id`, `whatsapp_number`), disabled registration (`403`), `/me` read/update, `/change-password`.
  - `complaints.py`: Student complaint CRUD (with `latitude`/`longitude`), feedback/closure, history.
  - `staff.py`: Assigned complaint listing/details (including coordinates), status state machine (`in_progress`, `resolved`, `invalid`), history.
  - `admin.py`: All complaints, single/bulk assignment & status updates, priority updates, staff & student CRUD/bulk import/activation/deactivation, admin password reset & reset audit history, analytics.
  - `upload.py`: Bounded streaming upload, magic-byte + Pillow sanitization, authorized file retrieval.
  - `notifications.py`: User notification feed, unread count, mark read / read all, FCM token register/unregister.
- **`services/`:**
  - `notification_service.py`: DB notification creation (`create_notification`, `notify_admins`) and read-state updates.
  - `fcm_service.py`: Lazy Firebase Admin app initialization, data-only multicast (`MAX_MULTICAST_TOKENS = 500`), `UnregisteredError` token deactivation, background `dispatch_push_notification`.
  - `fcm_token_service.py`: Upsert/reassign FCM tokens with `with_for_update()` locking and `MAX_ACTIVE_TOKENS_PER_USER = 10` pruning; scoped unregistration.
  - `storage_service.py`: `StorageBackend` protocol and 4 implementations (`LocalStorageBackend`, `DatabaseStorageBackend`, `PersistentDiskStorageBackend`, `S3StorageBackend`).
  - `whatsapp_notifier.py`: Optional `httpx` webhook client for `complaint.created` and `complaint.assigned` events.
- **Operational CLI Scripts:** `admin_bootstrap.py`, `staff_bootstrap.py`, `check_staff_counts.py`, `create_demo_users.py` (dev only).

### 3.2 Frontend (`frontend/src/`)
- **`api/`:** `client.js` (Fetch wrapper normalizing `VITE_API_URL`, injecting `Authorization: Bearer <token>`, dispatching `auth:unauthorized` on 401, parsing FastAPI `detail` errors) + domain modules (`admin.js`, `complaints.js`, `notifications.js`, `staff.js`, `upload.js`).
- **`context/AuthContext.jsx`:** Holds `user` and `loading` state, initializes session via `GET /api/v1/auth/me`, handles multi-identifier `login`, `logout` (with bounded FCM unregister), `updateProfile`, `changePassword`, and deferred FCM sync.
- **`lib/firebase.js` & `hooks/usePushNotifications.js`:** Registers `/firebase-messaging-sw.js?config=...`, manages explicit opt-in (`enablePushNotifications`), foreground message subscription, and module-level `authGeneration` / `activeUserId` guards against cross-account token leakage.
- **`components/layout/`:** `AppLayout.jsx`, `Sidebar.jsx`, `TopBar.jsx`, `ProtectedRoute.jsx` (role + `must_change_password` enforcement for `staff` and `student`), `NotificationDropdown.jsx`.
- **`components/ui/`:** Reusable primitives (`Alert`, `Badge`, `Button`, `Card`, `Input`, `PriorityBadge`, `Spinner`, `StatusBadge`, `ActivityTimeline`, `BrandLogo`).
- **`components/`:** `CampusMapPicker.jsx` (interactive campus grid + GPS + reset), `PushNotificationCard.jsx`, `ResetPasswordModal.jsx`, `UserFormModal.jsx`, `ComplaintDetailDrawer.jsx`, `ComplaintAttachment.jsx`, `TrendChart.jsx`, `DonutChart.jsx`, `BarList.jsx`.
- **`pages/`:** Role-scoped views under `auth/`, `student/`, `staff/`, `admin/`, and `shared/Profile.jsx`.

---

## 4. API Architecture

All domain endpoints are mounted under `/api/v1`:

| Prefix | Router | Key Endpoints |
| :--- | :--- | :--- |
| `/api/v1/auth` | `auth.py` | `POST /register` (403), `POST /login`, `GET /me`, `PATCH /me`, `POST /change-password` |
| `/api/v1/complaints/student` | `complaints.py` | `POST /`, `GET /`, `GET /{id}`, `POST /{id}/feedback`, `GET /{id}/feedback`, `GET /{id}/history` |
| `/api/v1/staff` | `staff.py` | `GET /complaints`, `GET /complaints/{id}`, `PATCH /complaints/{id}/status`, `GET /complaints/{id}/history` |
| `/api/v1/admin` | `admin.py` | `GET /complaints`, `GET /complaints/{id}`, `PATCH /complaints/bulk/assign`, `PATCH /complaints/bulk/status`, `PATCH /complaints/{id}/assign`, `PATCH /complaints/{id}/status`, `PATCH /complaints/{id}/priority`, `GET /complaints/{id}/history`, `GET /staff`, `POST /staff`, `POST /staff/bulk`, `PATCH /staff/{id}/activate`, `PATCH /staff/{id}/status`, `GET /students`, `POST /students`, `POST /students/bulk`, `PATCH /students/{id}/status`, `POST /users/{id}/reset-password`, `GET /users/{id}/password-reset-history`, `GET /analytics` |
| `/api/v1/upload` | `upload.py` | `POST /`, `GET /files/{object_id}` |
| `/api/v1/notifications` | `notifications.py` | `GET /`, `GET /unread-count`, `PATCH /{id}/read`, `PATCH /read-all`, `POST /fcm-tokens`, `POST /fcm-tokens/unregister` |

---

## 5. Authentication, Password Reset & Authorization Architecture

### 5.1 Multi-Identifier Login & Forced Password Change
```mermaid
sequenceDiagram
    participant U as User (Browser)
    participant FE as ProtectedRoute / AuthContext
    participant BE as FastAPI (deps.py / auth.py)
    U->>BE: POST /api/v1/auth/login {identifier, password}
    BE->>BE: Resolve email / student_id / employee_id / whatsapp_number
    BE-->>U: JWT + {user_id, role, must_change_password}
    U->>FE: Store token in localStorage & fetch /auth/me
    alt role in ["staff", "student"] and must_change_password == true
        FE->>U: Redirect to /{role}/change-password (defer FCM sync)
        BE-->>U: 403 on domain APIs until password changed
        U->>BE: POST /api/v1/auth/change-password
        BE-->>U: must_change_password = false
        FE->>BE: Sync FCM token (if permission already granted)
    else active user
        FE->>BE: Sync FCM token (if permission already granted)
        FE->>U: Route to /{role}/dashboard
    end
```

### 5.2 Admin Password Reset & Audit Flow
1. Admin opens `ResetPasswordModal` for a Student or Staff user and selects `generate` (server generates 16-char `secrets` password returned once in response) or `manual` (`8..100` chars), with `must_change_password` (default `true`) and optional `reason`.
2. `POST /api/v1/admin/users/{user_id}/reset-password` rejects `admin` targets (`403`), hashes the new password, updates `User.password_hash` and `User.must_change_password`, and inserts a `PasswordResetAudit` row (`target_user_id`, `admin_user_id`, `mode`, `must_change_password`, `reason`, `created_at`).
3. Admins inspect the audit trail via `GET /api/v1/admin/users/{user_id}/password-reset-history`.

### 5.3 Authorization & Isolation Rules
- `get_current_user`: Rejects missing/invalid JWT, `is_active == False`, or `account_status != "active"`.
- `require_password_changed`: Rejects `student` or `staff` with `must_change_password == True` (`HTTP 403`).
- `require_student` / `require_staff` / `require_admin`: Enforce role isolation.
- File downloads (`GET /api/v1/upload/files/{object_id}`): Explicitly check `admin` OR `complaint.student_id == current_user.id` OR `complaint.assigned_staff_id == current_user.id`.

---

## 6. Database Architecture & Relationships

```mermaid
erDiagram
    USERS ||--o{ COMPLAINTS : "submits (student_id)"
    USERS ||--o{ COMPLAINTS : "assigned (assigned_staff_id)"
    COMPLAINTS ||--o{ COMPLAINT_HISTORY : "tracks"
    USERS ||--o{ COMPLAINT_HISTORY : "actor / prev / new staff"
    COMPLAINTS ||--o| FEEDBACKS : "1-to-1"
    USERS ||--o{ FEEDBACKS : "submits (student_id)"
    USERS ||--o{ NOTIFICATIONS : "receives (user_id)"
    COMPLAINTS ||--o{ NOTIFICATIONS : "references (complaint_id)"
    USERS ||--o{ FCM_TOKENS : "registers (user_id)"
    USERS ||--o{ PASSWORD_RESET_AUDITS : "target (target_user_id)"
    USERS ||--o{ PASSWORD_RESET_AUDITS : "actor (admin_user_id)"
    UPLOADED_FILES {
        int id PK
        string object_id UK
        string content_type
        int size_bytes
        bytes data
    }
```

**Alembic Migration Chain (`backend/alembic/versions/` — 15 revisions):**
1. `4dcb038e44f3` — `create_user_table`
2. `951b04afe8c3` — `create_complaint_table`
3. `6099a5b14078` — `add_assigned_staff_id`
4. `3dc824816e82` — `add_resolution_note`
5. `4a9f7adc7718` — `add_feedback`
6. `9cd931942e54` — `add_notifications_table`
7. `5bddc1131563` — `add_complaint_history`
8. `a7c4e9b21f10` — `add_uploaded_files_table`
9. `b8e2f4c19a30` — `add_staff_metadata_and_activation_fields`
10. `c3f1a9d24b60` — `add_student_id_to_users`
11. `d4e5f6a7b8c9` — `add_invalid_complaint_status`
12. `e5f6a7b8c9d0` — `add_whatsapp_number_to_users`
13. `f6a7b8c9d0e1` — `add_fcm_tokens_table`
14. `a8b9c0d1e2f3` — `add_password_reset_audits_table`
15. `b9c0d1e2f3a4` — `add_complaint_coordinates` *(current repo head — production execution NOT confirmed)*

**Complaint–Upload Relationship:** `Complaint.image_url` stores the retrieval URL referencing `/api/v1/upload/files/{object_id}` (soft linkage resolved by `upload.py`).

---

## 7. Location & Staff Navigation Flow

1. **Submission (`NewComplaint.jsx` -> `POST /api/v1/complaints/student/`):** Student enters `location` text (building/room, optionally assisted by quick-zone chips) and optionally pins a point on `CampusMapPicker` or clicks `Use Current Location` (browser GPS).
2. **Validation (`schemas/complaint.py`):** Backend validates `latitude` (`-90..90`, finite, non-bool) and `longitude` (`-180..180`, finite, non-bool), requiring both or neither, while preserving `location` text.
3. **Assignment & Access:** Admin assignment (`PATCH /assign` or `/bulk/assign`) preserves `latitude` and `longitude`. Only the owning student, assigned staff, and admins can retrieve the complaint (and thus its coordinates).
4. **Staff Navigation (`staff/ComplaintDetails.jsx`):** When `latitude` and `longitude` are valid, staff see the pinned coordinates and a **Get Directions** link (`https://www.google.com/maps/dir/?api=1&destination={lat},{lng}`).

---

## 8. Push Notification (FCM) & File Storage Architecture

### 8.1 FCM Push Notification Flow
- **Opt-In:** `PushNotificationCard.jsx` triggers `Notification.requestPermission()`, registers `/firebase-messaging-sw.js?config=...`, obtains an FCM token via `VITE_FIREBASE_VAPID_KEY`, and calls `POST /api/v1/notifications/fcm-tokens`.
- **Token Management:** `fcm_token_service.py` upserts tokens (reassigning ownership on account switch) and caps active tokens per user at `10`. Logout calls `POST /api/v1/notifications/fcm-tokens/unregister` (bounded by a 2.5s timeout so logout never hangs).
- **Dispatch:** FastAPI `BackgroundTasks` invokes `dispatch_push_notification()` using a fresh `SessionLocal()`, sending data-only multicast messages (up to `500` tokens per batch) and deactivating `UnregisteredError` tokens.
- **Configuration Status:** `FCM_ENABLED` defaults to `false`. Push delivery is inactive until `FCM_ENABLED=true`, Firebase service-account credentials (`FIREBASE_CREDENTIALS_JSON` or `FIREBASE_CREDENTIALS_PATH`), and frontend `VITE_FIREBASE_*` variables are configured.

### 8.2 File Storage Architecture
`backend/services/storage_service.py` selects a backend via `STORAGE_BACKEND`:
- `local` (default): Writes to `backend/uploads/`. Explicitly blocked when `RENDER` env var is set.
- `db`: Stores sanitized image bytes in `uploaded_files` table (`LargeBinary` / PostgreSQL `BYTEA`).
- `disk`: Writes to `PERSISTENT_DISK_PATH` (validated absolute path).
- `s3`: Uses `boto3` for AWS S3 / Cloudflare R2 / MinIO (`S3_BUCKET_NAME`, `S3_ENDPOINT_URL`, `S3_REGION`, `S3_PREFIX`).

All uploads pass through `_read_upload_bounded` (5 MB max), `_detect_image_format` (magic bytes), and `_validate_and_sanitize_image` (Pillow `verify()` + re-save stripping EXIF, 25 MP pixel limit).

---

## 9. Integration & Deployment Architecture

- **Frontend Deployment (Vercel):** `frontend/vercel.json` configures SPA rewrites (`/(.*)` -> `/index.html`) and strict headers (`Service-Worker-Allowed: /`, `no-cache`) for `/firebase-messaging-sw.js`. Live URL: `https://campus-fix-virid.vercel.app/login`.
- **Backend & Database Deployment (Render + PostgreSQL/Supabase):** FastAPI + `pg8000` PostgreSQL (`STORAGE_BACKEND=db`, `disk`, or `s3`).
- **Deployment Qualification:** The location feature (`b9c0d1e2f3a4`) was committed in `5b2582452d3463b821fa0b405441072b6672d2d9`, but execution of `alembic upgrade head` on production PostgreSQL/Supabase and Render/Vercel redeployment are **not confirmed**.
