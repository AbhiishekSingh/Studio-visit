# FC Group – Customer Visit Digitization (Phase 2)

| Folder | What |
| --- | --- |
| `backend/` | FastAPI + PostgreSQL API: Studio sample issuance, customer feedback links, emails and reminders, reports, audit, D&D |
| `frontend/` | React + TypeScript web app for staff, plus the customers' public feedback page |

Quick start with Docker:
```
cp backend/.env.example backend/.env       # set FCV_JWT_SECRET, FCV_TOKEN_KEY and the SMTP_* mail settings
docker compose up --build                  # web app on http://localhost:8080
docker compose exec api python -m app.seed --demo
```
Without Docker, follow `backend/README.md`, then `frontend/README.md`.
