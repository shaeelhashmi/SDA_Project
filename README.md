# University Event Management System (UEMS) — v3.2

**Course:** Software Design and Architecture (Semester Project)  
**Architecture:** Hybrid (Client–Server React/FastAPI + Layered Modular Monolith + Event-Driven Pub/Sub via RabbitMQ & Transactional Outbox)

## Project Structure
* [SRS_UEMS_v3.2.md](./SRS_UEMS_v3.2.md) — Functional & Non-Functional Requirements + Verification Matrix
* [Architecture_UEMS_v3.2.md](./Architecture_UEMS_v3.2.md) — Architecture Design, Design Patterns & Mermaid UML Diagrams
* `backend/` — FastAPI modular backend, Pub/Sub subscribers, and `pytest` suite
* `frontend/` — React + TypeScript + Vite responsive web application
* `docker-compose.yml` — Production-style stack with PostgreSQL 16, RabbitMQ 3, FastAPI, Worker, and React

---

## Quick Start (Supabase PostgreSQL)

### 1. Configure `backend/.env`
Copy `backend/.env.example` to `backend/.env` and fill in your Supabase PostgreSQL connection string (Transaction Pooler URI from **Supabase Dashboard → Connect → Transaction pooler**):
```bash
cp backend/.env.example backend/.env
```

### 2. Start the Backend (FastAPI)
```bash
cd backend
./env/bin/uvicorn app.main:app --reload --port 8001
```
* API Docs: `http://localhost:8001/docs`
* Creates tables in Supabase `public` schema, enables Row Level Security (RLS), and seeds demo data on first startup.

### 3. Start the Frontend (React)
```bash
cd frontend
npm run dev
```
* Open `http://localhost:5173` in your browser.

### 4. Run Automated Tests
```bash
cd backend
./env/bin/python -m pytest -v
```

---

## Demo Accounts (Pre-seeded)
| Role | Username | Password |
| :--- | :--- | :--- |
| **Admin** | `admin` | `admin123` |
| **Society Lead (ACM)** | `lead` | `lead123` |
| **Check-in Staff** | `staff` | `staff123` |
| **Student** | `student` | `student123` |
