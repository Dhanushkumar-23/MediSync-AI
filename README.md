# MediSync AI — AI-Powered Medicine Supply Intelligence and Redistribution Platform

> **Central Concept:** *The medicine needed by one healthcare facility may already exist in another facility. MediSync AI makes that resource visible, predicts when it is needed, and intelligently recommends how to allocate it before a shortage occurs.*

MediSync AI is a multi-facility healthcare supply-chain decision-support platform built with **React + TypeScript + Vite + Tailwind CSS + Recharts + TanStack Query** on the frontend, **FastAPI + SQLAlchemy + Alembic + Pydantic** on the backend, **PostgreSQL** (with seamless SQLite local development support), and a **Pandas / NumPy / Scikit-learn** forecasting & optimization engine.

> **Disclaimer:** This platform is an operational decision-support prototype using deterministic simulated facility, inventory, consumption, and transportation datasets. It never autonomously authorizes medicine transfers or makes clinical treatment decisions.

---

## Key Modules Implemented

1. **Authentication & Role-Based Access Control (RBAC)** — JWT authentication, bcrypt password hashing, session expiration handling, and backend-enforced permissions for 5 roles (`super_admin`, `facility_admin`, `pharmacist`, `supply_chain_manager`, `viewer`).
2. **Executive Supply Intelligence Dashboard** — 10 clickable KPI cards, facility/category/date/search filters, and 7 live Recharts visualizations + critical risk indicator table.
3. **Facility Management & Interactive India Regional Map** — 8 simulated healthcare facilities across Maharashtra with real coordinate projection, facility comparison matrix, CRUD modals, and transport corridor highlighting.
4. **Centralized Medicine Master Catalogue** — 30 generic-matched medicines across 8 categories with duplicate-specification prevention, storage requirements, safety stock, MOQ, and supplier metadata.
5. **Inventory & Batch Management (FEFO)** — Batch-level tracking (`usable = current - reserved`), stock receipt, FEFO (First Expiry, First Out) consumption, adjustments, reservations/releases, negative-stock prevention, and full transaction audit trail.
6. **Predictive Stockout Intelligence** — Multi-method forecasting (`SMA`, `WMA`, `Exponential Smoothing`, and `Scikit-learn Ridge Regression`) with automatic holdout MAE/RMSE model selection, `<7d` insufficient-data fallbacks, and 7/15/30-day risk predictions.
7. **Medicine Expiry Intelligence** — FEFO-projected consumption before expiry across 7 expiry buckets, financial wastage estimation, and transfer eligibility checks (never recommends expired batches).
8. **Smart Resource Redistribution Engine** — Multi-constraint optimization matching shortage facilities with surplus donor batches while protecting donor safety stock + local demand, checking shelf life after transit, evaluating cold-chain/travel constraints, and providing transparent multi-factor explanations.
9. **Intelligent Procurement Planning** — Computes Reorder Points (`Avg Daily Demand × Lead Time + Safety Stock`), accounts for incoming POs/transfers and feasible redistribution coverage, rounds to MOQ/pack size, and supports PO approval & simulated receipt.
10. **Hybrid AI Decision Intelligence Assistant** — Natural-language interface strictly grounded in live database queries, distinguishing Historical Facts, Current Inventory, Forecasts, Recommendations, and Approved Actions.
11. **Transfer Management Workflow** — Atomic state machine (`pending_approval → approved → in_transit → received` or `rejected`) with stock reservation on approval, deduction on dispatch, destination batch creation & prediction refresh on receipt, and duplicate transfer prevention.
12. **Reports & Exports** — 10 operational reports with date/facility filters and downloadable **CSV** & **PDF** (ReportLab) exports.

---

## Demo Accounts (All 5 Roles)

| Role | Username | Password | Scope |
|---|---|---|---|
| **Super Administrator** | `superadmin` | `SuperAdmin@123` | Full Network & Settings |
| **Facility Administrator** | `facilityadmin` | `FacAdmin@123` | Facility A (Pune) |
| **Pharmacist / Inv. Mgr** | `pharmacist` | `Pharma@123` | Facility A (Pune) |
| **Pharmacist (Facility B)** | `pharmacist_b` | `PharmaB@123` | Facility B (Mumbai) |
| **Supply Chain Manager** | `supplychain` | `Supply@123` | Network Logistics & Approvals |
| **Viewer / Analyst** | `viewer` | `Viewer@123` | Read-Only Analytics & Reports |

---

## Interactive 3-Facility Demonstration Scenario

The deterministic seed creates **8 facilities**, **30 medicines**, **167 batches**, and **180 days of consumption history**, including the 3-facility flagship scenario:

| Medicine | Facility A (Pune) | Facility B (Mumbai) | Facility C (Nashik) |
|---|---:|---:|---:|
| **Ceftriaxone 1g (Medicine X)** | **5** (~4.0d Critical) | **100** (45 exp in 22d + 55 safe) | 20 |
| **Amoxicillin 500mg (Medicine Y)** | 80 (Surplus) | 10 (High Risk) | 15 |
| **Metformin 500mg (Medicine Z)** | 20 | 15 (High Risk) | 120 (Surplus) |

Click **Demo Walkthrough** in the top bar or sidebar to walk through all 10 end-to-end steps (prediction → surplus & expiry detection → match → proposal → approval → simulated dispatch → receipt → reduced shortage risk) or click **Reset Demo Scenario** at any time.

---

## Local Development Startup

### 1. Backend (FastAPI)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt

# Run Alembic migrations & seed deterministic dataset (uses SQLite by default; set DATABASE_URL for PostgreSQL)
alembic -c alembic.ini upgrade head
python -m app.simulation.seed

# Start API server on http://localhost:8000
uvicorn app.main:app --reload --port 8000
```

API interactive documentation is available at `http://localhost:8000/docs`.

### 2. Frontend (React + Vite)

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173` in your browser.

---

## Docker & PostgreSQL Deployment

Copy `.env.example` to `.env` and start all services (`db` PostgreSQL 16, `backend` FastAPI + Alembic + Seed, `frontend` Vite):

```bash
cp .env.example .env
docker compose up --build
```

---

## Running Automated Tests

### Backend (Pytest)
```powershell
cd backend
.\.venv\Scripts\pytest.exe -v
```

### Frontend (Vitest)
```powershell
cd frontend
npm run build
npm test
```
