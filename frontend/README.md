# FC Group – Customer Visit (React frontend)

React 18 + TypeScript + Vite. The app talks to the FastAPI backend (`../backend`) over `/api`. It covers both Studio sample
issuance and the D&D module, and it reuses the prototype's design.

## Run in development
```
# 1. backend (see ../backend/README.md)
cd ../backend && uvicorn app.main:app --reload            # API on :8000

# 2. frontend
npm install
npm run dev                                                # http://localhost:5173
```
Vite forwards `/api` and `/media` to `http://localhost:8000`. Set `VITE_API_TARGET` to forward to another address.
Because the browser only ever talks to the frontend's own address, the sign-in cookie works as in production.
In the backend `.env`, set `FCV_FRONTEND_URL=http://localhost:5173` so feedback links in emails open this app.

Demo sign-ins after `python -m app.seed --demo` all use the password `Studio@2026`:

| Who | Email | Sees |
| --- | --- | --- |
| Super Admin | rohan.mehta@example.com | everything |
| Studio Admin | kavita.iyer@example.com | all studios, emails, audit |
| Studio Manager | arjun.batra@example.com | Noida and Surat only |
| Studio Manager | emily.carter@example.com | New York only |
| D&D User | sneha.kulkarni@example.com | D&D only |

## Build and check
```
npm run typecheck      # TypeScript, strict
npm run build          # production bundle in dist/
```

## Browser test against the real backend
```
sh tests/reset_demo.sh               # rebuilds the demo database (development only)
npx vite preview --port 4173 &       # serves dist/ with the same /api forwarding
python tests/e2e.py                  # 34 checks, real Chrome, real API, real PostgreSQL
```
The test covers these flows:
- **Studio Manager:** a wrong password, the scoped menus and customer list, and the pending-feedback alert. Then the cart:
  step quantities, remove and undo, save, and a reload that keeps the session. Then checkout with a double click (one
  issue, one email), copying the customer link and recording staff feedback.
- **Customer:** the feedback page on a phone, and an invalid link.
- **Super Admin:** a correction (note version 2), a new user with a temporary password, settings validation, CSV export,
  the audit trail, and sign-out.
- **New user:** the forced password change at first sign-in.
- **D&D user:** the scoped menu, refusal of Studio pages, the courier tracking link, completing a follow-up with a next
  action, and the server refusing a new engagement for a blacklisted customer.

## How sign-in works
- **Access token:** kept in memory only, never in localStorage. Every call sends it as `Authorization: Bearer`.
- **Refresh:** the refresh token is an httpOnly, SameSite=Strict cookie the browser sends to `/api/auth/refresh`. On a
  401 the client refreshes once and retries the call. A page reload signs you back in silently while the session is
  valid (30 minutes idle, 12 hours at most).
- **Session ended:** if an administrator deactivates you or changes your access, the next call fails and you land on
  sign-in with the reason.
- **Menus:** they follow the `permissions` list from `/api/auth/me`. The server enforces the same rules on every call,
  so hidden buttons are a convenience, not the security.

## Structure
```
src/api/client.ts      fetch wrapper: token, refresh-and-retry, error shape, CSV download
src/api/types.ts       response shapes (mirror backend/app/api/serial.py)
src/lib/auth.tsx       sign-in state and permissions
src/components/        layout, design-system pieces, customer form
src/pages/             Today, Start a visit, Visit (cart, checkout, issued view, corrections), Visits, Customers,
                       Catalogue, Reports, Emails & Audit, Studios & users, Settings & couriers, D&D, public feedback
src/styles/            the prototype's design tokens and styles, plus a few additions
```

## Production
`Dockerfile` builds the bundle and serves it with nginx (`nginx.conf`). nginx forwards `/api` and `/media` to the
`api` service, sends every app route to `index.html`, and rate-limits the public feedback endpoint per IP. Serve it
over HTTPS, and set `FCV_COOKIE_SECURE=true` and `FCV_FRONTEND_URL=https://<your domain>` on the backend.
