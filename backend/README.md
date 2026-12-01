# FC Group – Customer Visit API (backend)

The server side of Customer Visit Digitization Phase 2: Studio sample issuance (CR §3) and the retained D&D module (CR §4).
Python 3.11+, FastAPI, SQLAlchemy 2, Alembic, and PostgreSQL 16. The React frontend talks to it over the JSON API under `/api`.

The rules follow the clickable prototype ("Studio Sample Desk"). Every rule the prototype simulated in the browser is now enforced
on the server: roles, studio scope, checkout locking, feedback tokens, the audit trail and numbering.

## Run it

### With Docker
```
cp .env.example .env          # then set FCV_JWT_SECRET and FCV_TOKEN_KEY
docker compose up --build     # PostgreSQL + API on :8000 + email/reminder worker
docker compose exec api python -m app.seed --demo
```

### Without Docker
```
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env          # point FCV_DATABASE_URL at your PostgreSQL
alembic upgrade head
python -m app.seed --demo     # masters + demo data; in development every user's password is Studio@2026
uvicorn app.main:app --reload
```
API docs (development only): http://localhost:8000/api/docs

Demo users: rohan.mehta@ (Super Admin), kavita.iyer@ (Studio Admin), arjun.batra@ (Noida, Surat), emily.carter@ (New York),
lakshmi.raman@ (Tirupur, Jaipur), sneha.kulkarni@ and farhan.qureshi@ (D&D). All are `@example.com`.

`python -m app.seed` without `--demo` loads masters only and prints a one-time temporary password per user. Users must change it
at first sign-in. Demo data is refused when `FCV_ENV=production`.

### Email
Email goes out over an SMTP relay with STARTTLS (Brevo or any relay). The setup is the same as in the existing ABG Customer
Follow-Up app (`AbhiishekSingh/customer`), with the same `.env` variables, so copy the values from that app's server `.env`:
```
SMTP_HOST=smtp-relay.brevo.com
SMTP_PORT=587
SMTP_LOGIN=...
SMTP_PASSWORD=...
MAIL_FROM_EMAIL=...
MAIL_FROM_NAME=FC Group – Studio Sample Desk
```
With `SMTP_HOST` blank, emails are written to the log instead of sent. In production the API refuses to start without these settings.
The sender address must be a verified sender (or domain) in the Brevo account.

### Scheduled jobs
```
*/5 * * * *  python -m app.jobs send-emails   # deliver queued emails and automatic retries
0 * * * *    python -m app.jobs reminders     # queue due reminders, then send
```
The `worker` service in docker-compose does the same in a loop.

### Tests
```
createdb fcvisit_test          # or set FCV_TEST_DATABASE_URL
pytest
```
The suite rebuilds the test database with Alembic, then runs each test in a transaction that is rolled back.
It has 36 tests and all pass. They cover sign-in, lockout, refresh rotation and reuse detection, idle timeout, and access
changes taking effect at once. They also cover studio and customer scoping, the pending-feedback alert, the cart rules,
version conflicts, and checkout. One test issues the same draft from two connections at once, and exactly one issue is created.
The rest cover corrections, voids, the public feedback link (invalid, withdrawn, expired and voided tokens, plus rate
limiting), email failure and retry, reminder scheduling, D&D separation, blacklist, dispatch and follow-up rules, the
append-only audit log, report scoping and CSV-injection escaping.

## Structure
```
app/core/        settings, database, security (argon2, JWT, token encryption), clock, errors
app/models/      SQLAlchemy tables (people, masters, visits, comms/audit, dd)
app/services/    business rules – every permission and scope check lives here
app/api/         FastAPI routers, request schemas, response shapes (serial.py)
app/jobs.py      email worker and reminder job
app/seed.py      masters and demo data
alembic/         migrations (0001 = initial schema + append-only audit trigger)
tests/           pytest against PostgreSQL
```

## Sign-in for the React app
1. `POST /api/auth/login {email, password}` returns `access_token` (15 minutes) and sets an httpOnly, SameSite=Strict
   `fcv_refresh` cookie. Keep the access token in memory only, never in localStorage.
2. Send `Authorization: Bearer <access_token>` on every call.
3. On a 401, call `POST /api/auth/refresh` (the cookie is sent automatically) and retry the call once. If refresh also returns
   401, show sign-in. `error.code` tells you why: `idle`, `deactivated` or `access_changed`.
4. If `must_change_password` is true, show the change-password screen (`POST /api/auth/change-password`). Other calls return 403
   until it is done.
5. `GET /api/auth/me` returns the user, their studios and a `permissions` list. Use it to show or hide screens. The server
   enforces the same permissions on every call regardless.

Errors always look like `{"error": {"code": "...", "messages": ["..."], ...}}`. Codes include `invalid`, `denied`, `not_found`,
`conflict` (stale version: reload), `pending_feedback` (with the alert), `open_draft`, `duplicate` (with matches),
`checkout_invalid` (with per-field errors), `blacklisted` and `locked`.

## API overview
| Area | Endpoints |
| --- | --- |
| Auth | `POST /auth/login`, `/auth/refresh`, `/auth/logout`, `/auth/change-password`, `GET /auth/me` |
| Masters (SA) | `/studios`, `/users` (+ `/active`, `/reset-password`), `/settings`, `/couriers` |
| Catalogue | `/sample-types`, `/samples` (+ `/photo` upload, `/active`) |
| Customers | `GET/POST /customers`, `/customers/search` (start a visit), `/customers/duplicates`, `GET/PUT /customers/{id}`, `/issue-emails` |
| Visits | `GET/POST /visits`, `/visits/pending/{customer}`, `/visits/{id}` + `/lines`, `/save`, `/cancel`, `/checkout-check`, `/checkout`, `/take-over` |
| After issue | `/visits/{id}/lines/{line}/feedback`, `/correct`, `/void`, `/link`, `/link/revoke`, `/link/regenerate`, `/emails`, `/activity` |
| Customer link (no sign-in) | `GET /public/feedback/{token}`, `POST /public/feedback/{token}/lines/{line}` |
| Emails | `GET /emails`, `POST /emails/{id}/retry`, `POST /jobs/reminders` |
| Reports | `/reports/studio-wise`, `/reports/customer-wise`, `/reports/pending-feedback` (add `format=csv` to export) |
| Audit | `GET /audit` |
| D&D | `/dd/dashboard`, `/dd/engagements` + `/samples`, `/dispatch`, `/follow-up`, `/next-action`, `/order`, `/contacts`, `/close`, `/reopen`; `PUT /dd/customers/{id}/blacklist` |

Writes that can collide (cart, customer, D&D header) accept the record's `version`. A stale version returns 409.

## Security and audit (Q1SSL baseline)
- **Audit trail:** every add, edit, cancel, void and sign-in is recorded with user, time, IP and request id, plus before and
  after values. Record views are logged at most once per user per minute. The audit table is append-only, enforced by a
  database trigger that blocks UPDATE, DELETE and TRUNCATE.
- **No hard deletes:** masters are deactivated, cart lines and correction removals are marked removed, drafts are cancelled
  and issues voided.
- **Snapshots:** issued visits keep studio, customer and sample snapshots, and every Sample Issue Note version is stored.
  Renaming a master never changes a past transaction.
- **Authorization:** checked on every request in the service layer, including studio scope in SQL. Studio Managers only see
  customers linked to their studios. D&D and Studio data are fully separated.
- **Passwords:** argon2 hashes, lockout after 5 failures, generic sign-in errors.
- **Sessions:** refresh tokens rotate, and a replayed old token ends the session. Deactivating a user or changing their
  role or studios cuts off their sessions at once.
- **Feedback links:** 256-bit random tokens, looked up by HMAC and stored encrypted (Fernet) so reminders can repeat the
  same link. They can expire, be withdrawn or be replaced, and each sample can be answered once. The public endpoint is
  rate-limited per IP and returns no staff or internal data.
- **Checkout:** runs in one transaction with the visit row locked. Numbers come from atomic counters with unique
  constraints, so a double click gives one issue, one number and one email.
- **Uploads:** photos are type-checked by content (PNG, JPEG, WebP) and size-limited.
- **Exports:** CSV export escapes formula characters.
- **HTTP:** security headers (nosniff, frame deny, no-referrer, no-store on API responses). In production, docs are off
  and startup refuses weak secrets or insecure cookies.

## Business rules (to be confirmed by FC Group)
These follow the BR list in the compliance report. Items marked *setting* can be changed in `/settings` without code changes.
- BR-01: an override reason is optional unless `require_override_reason` is on (*setting*).
- BR-02: links are valid for 30 days (*setting*), frozen on each issue when it is created.
- BR-03: reminders go out on days 3, 7 and 14 (*setting*), at most one per issue per studio-local day, and stop per sample.
- BR-04: a correction may remove a line that already has feedback. The line is kept, marked removed, and stays in the
  version history.
- BR-05: a change of customer withdraws the old link and emails a new one. Earlier feedback stays on the lines and records
  which customer gave it (`fb_customer_id`).
- BR-06 and BR-07: only Super Admin can void and correct. Studio Admin can retry emails and view the audit trail.
- BR-08: staff can record feedback; it is marked with the channel and who recorded it.
- BR-10: pending feedback at another manager's studio shows as a count and studio name only.
- BR-12: back-dating up to 30 days, a 30-minute idle timeout and 3 email attempts with backoff (*settings*).
- BR-14: the D&D follow-up is due 7 days after delivery (*setting*).
- BR-15 to BR-17: blacklisted customers are blocked from new D&D engagements except by Super Admin with a reason. Studio
  sees the status as a warning only. D&D users and Super Admin can blacklist. Only Super Admin can reopen an engagement.
- BR-19: tracking numbers are 4–30 characters, saved in capitals, and unique per courier.
- BR-20: numbering is `V-NOI-0001`, `SIN-NOI-2026-0001` (per studio per year, in the studio's local year), `DD-2026-0001`
  and `C-0001`.

Visit dates, "today", reminder days and issue years use each studio's time zone (New York runs on its own calendar).

## Known limits and next steps
- **Sign-in:** email and password only. SSO and email-based password reset are not built; an Admin resets passwords.
- **Rate limiting:** the public-link limiter is in memory per process. With several API workers, rate-limit at the reverse
  proxy or move it to Redis.
- **Photos:** stored on local disk (`FCV_MEDIA_DIR`). Use object storage (S3 or Azure Blob) for multi-server hosting.
- **Email:** sent over the SMTP relay. Brevo's delivery and bounce webhooks are not wired in yet.
- **Not verified here:** the Docker image builds and docker-compose were not run in this environment.
- **Frontend:** the React app is in `../frontend` and is tested against this API with a real browser.
