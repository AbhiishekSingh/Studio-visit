"""Email outbox, delivery worker, retries and the reminder job (CR 3.3, 3.4)."""
import logging
import smtplib
import ssl
import uuid
from datetime import timedelta
from email.message import EmailMessage
from email.utils import formataddr

from sqlalchemy import select

from app.core import clock
from app.core.config import get_settings
from app.core.errors import Denied, Invalid, NotFound
from app.core.security import decrypt
from app.models import Email, EmailAttempt, FeedbackToken, Issue, User, Visit
from app.services import audit, numbering
from app.services import settings as settings_svc
from app.services.context import SYSTEM_ACTOR, Ctx
from app.services.rules import fmt_qty

log = logging.getLogger("fcv.email")
BACKOFF_MINUTES = [5, 30, 120]


def feedback_url(token: str) -> str:
    return f"{get_settings().frontend_url.rstrip('/')}/feedback/{token}"


def queue(ctx: Ctx, v: Visit, kind: str, reminder_days: list[int] | None = None) -> Email:
    """Content is fixed now (snapshot). Delivery happens in the worker, outside the user's request."""
    issue = v.issue
    lines = [l for l in v.lines if l.fb_status != "Received"] if kind == "Reminder" else list(v.lines)
    st, cs, tok = v.studio_snap, v.customer_snap or {}, issue.token
    owner = ctx.db.get(User, v.created_by_id) if v.created_by_id else None
    subject = {
        "Issue summary": f"Samples issued at {st['name']} – {issue.no}",
        "Reminder": f"Reminder: share feedback on {len(lines)} sample{'' if len(lines) == 1 else 's'} – {issue.no}",
        "Corrected issue summary": f"Corrected: samples issued at {st['name']} – {issue.no} (v{issue.version})",
        "New feedback link": f"New feedback link – {issue.no}",
    }[kind]
    e = Email(no=f"E-{numbering.next_value(ctx.db, 'email'):05d}", issue_id=issue.id, token_id=tok.id if tok else None, kind=kind,
              to_addr=issue.email, cc_addr=owner.email if owner else "", subject=subject, reminder_days=reminder_days or [],
              status="Queued", next_attempt_at=clock.now(),
              snap={"studio": st["name"], "first_name": (cs.get("name") or "").split(" ")[0], "issue_no": issue.no, "version": issue.version,
                    "expires_at": tok.expires_at.isoformat() if tok else None,
                    "lines": [{"id": str(l.id), "code": l.code, "name": l.name, "qty": fmt_qty(l.qty), "unit": l.unit} for l in lines]})
    ctx.db.add(e)
    ctx.db.flush()
    audit.log(ctx, "Email", e.id, issue.no, "Email queued", f"{kind} to {e.to_addr}", studio_id=v.studio_id, customer_id=v.customer_id)
    return e


def render(e: Email, token_value: str | None) -> tuple[str, str]:
    link = feedback_url(token_value) if token_value else "(link unavailable)"
    return e.subject, compose(e.kind, e.snap, link)


def compose(kind: str, s: dict, link: str) -> str:
    """The plain-text body. Used for sending and for the preview on the Review and issue page."""
    rows = "\n".join(f"  {l['code']}  {l['name']} – {l['qty']} {l['unit']}" for l in s["lines"])
    exp = (s.get("expires_at") or "")[:10]
    intro = {
        "Issue summary": f"Thank you for visiting {s['studio']}. These samples were issued to you under {s['issue_no']}:",
        "Reminder": f"We'd value your feedback on the samples from {s['studio']} ({s['issue_no']}) that you haven't rated yet:",
        "Corrected issue summary": f"Your sample issue {s['issue_no']} from {s['studio']} was corrected (version {s['version']}). It now lists:",
        "New feedback link": f"Here is a new feedback link for the samples from {s['studio']} ({s['issue_no']}):",
    }[kind]
    return (f"Hello {s['first_name'] or 'there'},\n\n{intro}\n\n{rows}\n\nShare your feedback on each sample here (no sign-in needed):\n{link}\n"
            f"\nThis link works until {exp}.\n\nFC Group")


NOT_SET_UP = ("Not sent yet: email is not set up on the server (SMTP_HOST, SMTP_LOGIN, SMTP_PASSWORD or MAIL_FROM_EMAIL is "
              "missing in .env). It goes out automatically once email is set up.")


def explain_smtp_error(x: Exception) -> str:
    """Turn an SMTP failure into a message that says what to fix."""
    s = get_settings()
    raw = str(x).strip() or x.__class__.__name__
    if isinstance(x, smtplib.SMTPAuthenticationError):
        return (f"Login rejected by {s.smtp_host}. Check SMTP_LOGIN and SMTP_PASSWORD (for Brevo: the SMTP login and an SMTP key "
                f"from SMTP & API settings, not the account password). [{raw}]")
    if isinstance(x, smtplib.SMTPSenderRefused):
        return f"Sender {s.mail_from_email} refused. MAIL_FROM_EMAIL must be a verified sender or domain in Brevo. [{raw}]"
    if isinstance(x, smtplib.SMTPRecipientsRefused):
        return f"Recipient address refused by the mail server. [{raw}]"
    if isinstance(x, (smtplib.SMTPConnectError, smtplib.SMTPServerDisconnected, TimeoutError, ConnectionError, OSError)) \
            and not isinstance(x, smtplib.SMTPResponseException):
        return (f"Could not reach {s.smtp_host}:{s.smtp_port}. Check SMTP_HOST and SMTP_PORT, and that the server's firewall or "
                f"hosting provider allows outgoing connections on port {s.smtp_port}. [{raw}]")
    return raw


def _deliver(to: str, cc: str, subject: str, body: str) -> None:
    """Plain smtplib over STARTTLS (port 587) or SSL (port 465), the same as the existing ABG Follow-Up app."""
    s = get_settings()
    mode = s.email_mode
    if mode == "console":
        log.info("EMAIL (console mode, not sent) to=%s cc=%s subject=%s\n%s", to, cc, subject, body)
        return
    if mode == "fail":  # used by tests to simulate an outage
        raise RuntimeError("Mail server timed out (421).")
    msg = EmailMessage()
    msg["From"] = formataddr((s.mail_from_name, s.mail_from_email))
    msg["To"], msg["Subject"] = to, subject
    recipients = [to]
    if cc:
        msg["Cc"] = cc
        recipients += [c.strip() for c in cc.split(",") if c.strip()]
    msg.set_content(body)
    ctx = ssl.create_default_context()
    if s.smtp_port == 465:
        server = smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, timeout=20, context=ctx)
    else:
        server = smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=20)
    with server as smtp:
        if s.smtp_port != 465 and s.smtp_starttls:
            smtp.starttls(context=ctx)
        smtp.login(s.smtp_login, s.smtp_password)
        smtp.send_message(msg, from_addr=s.mail_from_email, to_addrs=recipients)


def link_live(ctx: Ctx, e: Email) -> bool:
    """An email is only worth sending if the link inside it still works."""
    issue = ctx.db.get(Issue, e.issue_id)
    v = issue.visit if issue else None
    if not v or v.status != "Issued":
        return False
    tok = ctx.db.get(FeedbackToken, e.token_id) if e.token_id else None
    return bool(tok and tok.current and not tok.revoked_at and clock.now() <= tok.expires_at)


def attempt(ctx: Ctx, e: Email, auto: bool = True) -> bool:
    now = clock.now()
    tok = ctx.db.get(FeedbackToken, e.token_id) if e.token_id else None
    if not link_live(ctx, e):
        e.status, e.next_attempt_at, e.last_error = "Failed", None, "Not sent: the feedback link no longer works."
        ctx.db.add(EmailAttempt(email_id=e.id, at=now, ok=False, error=e.last_error, auto=auto, by_name=ctx.name))
        return False
    if get_settings().email_mode == "unconfigured":
        # Keep it in the queue without using up retries; the worker sends it once SMTP is set up.
        e.status, e.last_error, e.next_attempt_at = "Queued", NOT_SET_UP, now + timedelta(minutes=5)
        return False
    subject, body = render(e, decrypt(tok.token_enc) if tok else None)
    e.attempts += 1
    try:
        _deliver(e.to_addr, e.cc_addr, subject, body)
        ok, err = True, ""
    except Exception as x:  # noqa: BLE001 - any delivery failure is recorded and retried
        ok, err = False, explain_smtp_error(x)[:500]
        log.warning("Email %s to %s failed: %s", e.no, e.to_addr, err)
    ctx.db.add(EmailAttempt(email_id=e.id, at=now, ok=ok, error=err, auto=auto, by_name=ctx.name))
    issue = ctx.db.get(Issue, e.issue_id)
    if ok:
        e.status, e.sent_at, e.next_attempt_at, e.last_error = "Sent", now, None, None
        if e.kind == "Reminder":
            issue.reminders_sent = sorted(set(issue.reminders_sent or []) | set(e.reminder_days or []))
            issue.last_reminder_at = now
    else:
        e.status, e.last_error = "Failed", err
        max_try = settings_svc.get(ctx.db, "auto_retry_max")
        e.next_attempt_at = now + timedelta(minutes=BACKOFF_MINUTES[min(e.attempts - 1, len(BACKOFF_MINUTES) - 1)]) if e.attempts < max_try else None
    v = issue.visit
    audit.log(ctx, "Email", e.id, issue.no, "Email sent" if ok else "Email failed",
              f"{e.kind} to {e.to_addr}{' (automatic)' if auto else ''}{'' if ok else ' – ' + err}", studio_id=v.studio_id, customer_id=v.customer_id)
    return ok


def send_due(db, limit: int = 100) -> dict:
    """Worker: send queued emails and automatic retries. Safe to run on several workers at once (SKIP LOCKED)."""
    ctx = Ctx(db, actor_label=SYSTEM_ACTOR)
    rows = list(db.scalars(select(Email).where(Email.status.in_(("Queued", "Failed")), Email.next_attempt_at.is_not(None),
                                                 Email.next_attempt_at <= clock.now()).order_by(Email.created_at)
                           .limit(limit).with_for_update(skip_locked=True)))
    sent = failed = waiting = 0
    for e in rows:
        if attempt(ctx, e, auto=True):
            sent += 1
        elif e.status == "Queued":
            waiting += 1
        else:
            failed += 1
    db.commit()
    out = {"sent": sent, "failed": failed}
    if waiting:
        out["waiting_for_email_setup"] = waiting
    return out


def send_due_now() -> None:
    """Run right after a request that queued an email, so the customer gets it at once instead of at the next worker run."""
    if not get_settings().email_send_immediately:
        return
    from app.core.db import session
    try:
        with session() as db:
            send_due(db, limit=20)
    except Exception:  # noqa: BLE001 - the worker picks it up on its next run
        log.exception("Immediate email send failed; the worker will retry.")


def status() -> dict:
    s = get_settings()
    return {"mode": s.email_mode, "host": s.smtp_host, "port": s.smtp_port, "from": s.mail_from_email,
            "from_name": s.mail_from_name, "immediate": s.email_send_immediately}


def retry(ctx: Ctx, email_id: uuid.UUID) -> Email:
    ctx.require("comms.retry")
    e = ctx.db.scalar(select(Email).where(Email.id == email_id).with_for_update(of=Email))
    if not e:
        raise NotFound("Email not found.")
    issue = ctx.db.get(Issue, e.issue_id)
    if not ctx.can_studio(issue.visit.studio_id):
        raise Denied()
    if e.status == "Sent":
        raise Invalid("This email was already sent.")
    if not link_live(ctx, e):
        raise Invalid("This email’s feedback link no longer works (withdrawn, expired or replaced). Issue a new link instead of retrying.")
    if get_settings().email_mode == "unconfigured":
        raise Invalid("Email is not set up on the server yet (SMTP settings missing in .env). The email stays queued and goes out once it is set up.")
    audit.log(ctx, "Email", e.id, issue.no, "Retry requested", f"Attempt {e.attempts + 1}", studio_id=issue.visit.studio_id)
    attempt(ctx, e, auto=False)
    ctx.db.commit()
    return e


def list_emails(ctx: Ctx, status: str = "", kind: str = "", visit_id: uuid.UUID | None = None, limit: int = 50, offset: int = 0):
    if visit_id is None:
        ctx.require("comms.view")
    stmt = select(Email).join(Issue).join(Visit).where(Visit.studio_id.in_(ctx.studio_ids()))
    if status:
        stmt = stmt.where(Email.status == status)
    if kind:
        stmt = stmt.where(Email.kind == kind)
    if visit_id:
        stmt = stmt.where(Visit.id == visit_id)
    rows = list(ctx.db.scalars(stmt.order_by(Email.created_at.desc())))
    return rows[offset:offset + limit], len(rows)


# ---------------- reminder job ----------------
def reminders_due(db) -> list[tuple[Visit, list[int]]]:
    out = []
    for v in db.scalars(select(Visit).where(Visit.status == "Issued")):
        from app.services.visits import link_state
        issue = v.issue
        if link_state(issue) != "open" or all(l.fb_status == "Received" for l in v.lines):
            continue
        tz = v.studio_snap.get("timezone", "Asia/Kolkata")
        today = clock.local_date(tz)
        # A failed or queued reminder for the current link is retried instead of queuing another.
        if db.scalar(select(Email.id).where(Email.issue_id == issue.id, Email.kind == "Reminder", Email.status.in_(("Queued", "Failed")),
                                            Email.token_id == issue.token.id, Email.next_attempt_at.is_not(None)).limit(1)):
            continue
        if issue.last_reminder_at and clock.local_date(tz, issue.last_reminder_at) == today:
            continue  # at most one reminder per visit per day
        elapsed = (today - clock.local_date(tz, issue.token.created_at)).days
        days = [d for d in issue.reminder_days if elapsed >= d and d not in (issue.reminders_sent or [])]
        if days:
            out.append((v, days))
    return out


def run_reminders(db) -> dict:
    ctx = Ctx(db, actor_label=SYSTEM_ACTOR)
    due = reminders_due(db)
    for v, days in due:
        queue(ctx, v, "Reminder", reminder_days=days)
    audit.log(ctx, "Job", "reminders", "", "Reminder job ran", f"{len(due)} reminder(s) queued", scope="admin")
    db.commit()
    return {"queued": len(due)}
