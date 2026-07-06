# CareSense AI : Interview Analysis Platform

A full-stack, local-first system that transcribes audio files, extracts structured insights, indexes transcripts with embeddings for semantic search, and hosts an AI Assistant built on **ADK 2.0** to perform multi-interview analytics.

---

## Project Structure

- **`interview-analysis-agent/`**: The ADK 2.0 Python Agent, containing system instructions, tools, and the evaluation lifecycle.
- **`backend/`**: A FastAPI web server + Celery worker backend utilizing SQLAlchemy and `pgvector` on PostgreSQL.
- **`frontend/`**: A high-fidelity Next.js App Router dashboard built using Vanilla CSS glassmorphic style.
- **`docker-compose.yml`**: A unified orchestrator defining services for the database (PostgreSQL with `pgvector`), Redis task queue broker, FastAPI backend, and Celery worker.

---

## Setup & Running Guide

### Prerequisites
- Docker & Docker Compose
- Node.js (v18+) & npm
- Python 3.11 with `uv` (optional, for direct local execution)

---

### Step 1: Boot Infrastructure (Docker)
Start the PostgreSQL and Redis containers, along with the backend/worker:
```bash
docker-compose up --build
```
This runs:
- PostgreSQL at `localhost:5432` (db: `interview_db`, user: `postgres`, password: `postgres`)
- Redis at `localhost:6379`
- FastAPI backend at `http://localhost:8000`

---

### Step 2: Start Next.js Frontend
Navigate to the `frontend/` directory, install dependencies, and run the development server:
```bash
cd frontend
npm install
npm run dev
```
Open `http://localhost:3000` to view the beautiful glassmorphic dashboard!

---

### Step 3: Local Developer Execution (Without Docker)
If you prefer running components directly on your host machine:

#### Backend:
1. Create a Python virtual environment:
   ```bash
   cd backend
   uv venv
   .venv\Scripts\activate
   uv pip install -r requirements.txt
   ```
2. Set Environment Variables:
   - `DATABASE_URL=postgresql://postgres:postgres@localhost:5432/interview_db`
   - `REDIS_URL=redis://localhost:6379/0`
3. Run FastAPI:
   ```bash
   uv run uvicorn main:app --reload
   ```
4. Run Celery Worker (separate terminal):
   ```bash
   uv run celery -A tasks worker --loglevel=info
   ```

#### ADK 2.0 Agent Playground:
To run the standalone ADK agent CLI tools or play with the playground web interface:
```bash
cd interview-analysis-agent
agents-cli install
agents-cli playground
```

---

## Running Backend Tests
We provide a comprehensive pytest suite that runs against an in-memory SQLite database (mocking pgvector for SQLite support) to check file uploads, job queues, details, and chat routing:
```bash
cd backend
uv run pytest
```
All tests should pass.
