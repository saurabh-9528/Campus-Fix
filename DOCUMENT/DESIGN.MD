# CampusFix — Design System & UI/UX Specification

**Status:** Reflects Actual Codebase Implementation  
**Source of Truth:** `frontend/src/index.css`, `frontend/index.html`, `frontend/public/manifest.webmanifest`, `frontend/src/components/**`, `frontend/src/pages/**`
**Last Verified:** 2026-11-30

> **Note:** All tokens, layouts, and component behaviors documented below are derived directly from the implemented frontend codebase.

---

## 1. Product Design Philosophy

CampusFix uses a clean, high-clarity, utility-first SaaS dashboard aesthetic built with **Tailwind CSS v4** (`@import "tailwindcss";`) and **Lucide React** icons, packaged with a PWA web manifest (`manifest.webmanifest`). The interface prioritizes:
- **Role Isolation:** Distinct portal views (`Student`, `Staff`, `Admin`) and role-scoped sidebar navigation (`Sidebar.jsx`).
- **Low-Friction Triage:** Scannable status and priority badges, summary KPI cards, bulk action bars, slide-over drawers (`ComplaintDetailDrawer.jsx`), and clear inline action panels.
- **Responsive Parity:** Desktop data tables paired with mobile card views for complaint lists and dashboards.

---

## 2. Design System: Color & Typography

### 2.1 Typography (`frontend/index.html`, `frontend/src/index.css`)
- **Font Family:** `'Inter', 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif` (`--font-sans`), loaded via Google Fonts (`Inter` and `Plus Jakarta Sans`).
- **Hierarchy (Observed Usage):**
  - Page Titles (`h1`): `text-2xl font-bold text-gray-900`
  - Section Headings (`h2`): `text-lg font-semibold text-gray-900`
  - Table Headers / Micro-labels: `text-xs font-medium text-gray-500 uppercase tracking-wider`
  - Body Copy: `text-sm text-gray-600` / `text-gray-700`

### 2.2 Color Tokens (`frontend/src/index.css` `@theme`)
- **Primary Palette (Emerald Green):**
  - `--color-primary-50: #ecfdf5`
  - `--color-primary-100: #d1fae5`
  - `--color-primary-200: #a7f3d0`
  - `--color-primary-300: #6ee7b7`
  - `--color-primary-400: #34d399`
  - `--color-primary-500: #10b981`
  - `--color-primary-600: #059669`
  - `--color-primary-700: #047857`
  - `--color-primary-900: #064e3b`
- **Semantic & Surface Colors:**
  - `--color-success: #10b981` (Green)
  - `--color-warning: #f59e0b` (Amber)
  - `--color-danger: #ef4444` (Red)
  - `--color-neutral: #64748b` (Slate)
  - `--color-progress: #8b5cf6` (Violet)
  - `--color-surface-50: #f8fafc`

### 2.3 Status & Priority Badges (`StatusBadge.jsx`, `PriorityBadge.jsx`)
| Component | Value | Variant | Display Label |
| :--- | :--- | :--- | :--- |
| `StatusBadge` | `submitted` | `warning` | Submitted |
| `StatusBadge` | `assigned` | `info` | Assigned |
| `StatusBadge` | `in_progress` | `progress` | In Progress |
| `StatusBadge` | `resolved` | `success` | Resolved |
| `StatusBadge` | `closed` | `neutral` | Closed |
| `StatusBadge` | `invalid` | `danger` | Invalid / Not Found |
| `PriorityBadge` | `low` | `neutral` | Low |
| `PriorityBadge` | `medium` | `info` | Medium |
| `PriorityBadge` | `high` | `high` | High |
| `PriorityBadge` | `critical` | `danger` | Critical |

---

## 3. Layout & Navigation Structure

- **Shell (`AppLayout.jsx`):** Full-height flex layout with `Sidebar` on `lg:`+ screens (slide-over drawer on mobile), sticky `TopBar`, and scrollable `<main>`.
- **TopBar (`TopBar.jsx`):** Mobile menu toggle, portal title, `NotificationDropdown` (bell with unread badge, 60s poll + foreground FCM updates), user info, and logout button.
- **Navigation Links (`Sidebar.jsx`):**
  - **Student:** Dashboard (`/student/dashboard`), My Complaints (`/student/complaints`), New Complaint (`/student/complaints/new`), Profile (`/student/profile`).
  - **Staff:** Dashboard (`/staff/dashboard`), Assigned Complaints (`/staff/complaints`), Profile (`/staff/profile`).
  - **Admin:** Dashboard (`/admin/dashboard`), All Complaints (`/admin/complaints`), Analytics (`/admin/analytics`), Manage Staff (`/admin/staff`), Manage Students (`/admin/students`), Profile (`/admin/profile`).
- **Standalone Auth Views (No AppLayout):** `/login` (`Login.jsx`), `/change-password`, `/staff/change-password`, and `/student/change-password` (`ChangePassword.jsx`).

---

## 4. Role-Specific Interface Features

- **Student Interface (`frontend/src/pages/student/`):**
  - `Dashboard.jsx`: Greeting, quick-report category links, 4 status KPI cards, recent 5 complaints, resolution progress bar, reporting tips.
  - `NewComplaint.jsx`: Category grid, title/description with character counters, `location` text input + 5 quick-zone chips (`Hostel Block`, `Academic Block`, `Library`, `Cafeteria`, `Sports Complex`), toggleable `CampusMapPicker` (interactive grid + `Use Current Location` GPS + `Reset Pin`), priority selector, drag-and-drop image upload, live ticket preview, and accountability notice.
  - `ComplaintList.jsx` & `ComplaintDetails.jsx`: Synced status tabs (`All`, `Pending`, `In Progress`, `Resolved`, `Invalid / Not Found`), search (`#ID`, title, location), filters/sort, stage progress indicator, attachment preview (`ComplaintAttachment.jsx`), activity timeline (`ActivityTimeline.jsx`), and 1–5 star feedback form when `resolved`.
- **Staff Interface (`frontend/src/pages/staff/`):**
  - `ChangePassword.jsx`: Mandatory password rotation card (`8..100` chars, non-whitespace, confirm match) for `staff` and `student`, plus Sign Out button.
  - `Dashboard.jsx`: Refreshable KPI strip, priority-sorted Active Assignments queue with inline `Start Work` button and `Pin attached` coordinate indicator, completion summary, field inspection checklist.
  - `ComplaintList.jsx` & `ComplaintDetails.jsx`: Filterable/searchable queue, `Pinned Location` card with `Lat`/`Lng` and **Get Directions** Google Maps link when coordinates are valid, and actions for `Start Working` (`in_progress`), `Mark as Resolved` (`resolved` + required note), and `Mark Invalid / Not Found` (`invalid` + required note).
- **Admin Interface (`frontend/src/pages/admin/`):**
  - `Dashboard.jsx`: 5-card KPI strip, `Unassigned & Urgent Queue` with inline `+ Quick Assign` and `ComplaintDetailDrawer`, `TrendChart` (weekly/daily), `BarList` category breakdown, `Staff Workload` table, and quick `UserFormModal` triggers (`+ Add Student`, `+ Add Staff`, `Bulk CSV`).
  - `ComplaintList.jsx` & `ComplaintDetails.jsx`: 5 summary cards, keyboard `/` search, filters (status/category/priority/assignee), CSV export, bulk selection bar (bulk assign + bulk status update), repeat-offender badge (`invalid_complaint_count >= 2`), coordinates + Google Maps link, priority & assignment controls, and `ActivityTimeline`.
  - `StaffList.jsx` & `StudentList.jsx`: Summary strips, search/department/status filters, CSV export, `UserFormModal` (single + bulk CSV), `Activate` / `Deactivate` / `Reactivate`, `ResetPasswordModal` (with `Reset Password` and `Reset History` tabs, show/hide & copy temp password), and `invalid_complaint_count >= 2` badge on `StudentList`.
  - `Analytics.jsx`: KPI cards, `TrendChart`, `DonutChart` (status & category), `BarList` (priority), and Staff Workload table + CSV export.
- **Shared Profile (`frontend/src/pages/shared/Profile.jsx`):**
  - Displays identity card, account details (editable `full_name` and password change for `admin` only; read-only/admin-managed for `student` and `staff`), complaint overview counts, and `PushNotificationCard` for explicit FCM opt-in.

---

## 5. Responsive Design & Accessibility

- **Responsive Patterns (`IMPLEMENTED`):** Mobile slide-out sidebar, dual table/card rendering, responsive grids, slide-over `ComplaintDetailDrawer`.
- **Accessibility (`PARTIALLY IMPLEMENTED` / `NEEDS VERIFICATION`):** Focus-visible rings on inputs/selects and Escape/click-outside handling on `NotificationDropdown`; some icon-only buttons lack `aria-label` attributes, and a full WCAG 2.1 AA audit has not been performed.

---

## 6. Forms, Tables, Dashboards & Feedback States

- **Loading State:** Centered `<Spinner />` and `FullPageSpinner`.
- **Error & Success States:** `<Alert type="error" | "success" />` banners.
- **Empty States:** Dashed-border empty-state cards with muted Lucide icon, title, and helper copy.

---

## 7. Future Design Improvements (`PLANNED` / `NOT IMPLEMENTED`)

- Add `aria-label` and `aria-expanded` attributes consistently across all icon buttons and dropdowns.
- Add server-backed pagination controls to complaint tables.
- Remove unused legacy `frontend/src/pages/auth/Register.jsx` file if public registration remains permanently disabled.
