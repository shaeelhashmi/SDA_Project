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

## Quick Start (Local Development — Zero External Services Needed)

### 1. Start the Backend (FastAPI)
```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8001
```
* API Docs: `http://localhost:8001/docs`
* Runs with SQLite + in-process Pub/Sub Outbox by default, or switch to PostgreSQL + RabbitMQ via `.env` (`DATABASE_URL`, `RABBITMQ_URL`).

### 2. Start the Frontend (React)
```powershell
cd frontend
npm.cmd run dev
```
* Open `http://localhost:5173` in your browser.

### 3. Run Automated Tests
```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```

---

## Demo Accounts (Pre-seeded)
| Role | Email | Password |
| :--- | :--- | :--- |
| **Admin** | `admin@university.edu` | `admin123` |
| **Society Lead (ACM)** | `lead@university.edu` | `lead123` |
| **Check-in Staff** | `staff@university.edu` | `staff123` |
| **Student** | `student@university.edu` | `student123` |
