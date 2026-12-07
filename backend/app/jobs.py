"""Scheduled jobs. Run from cron or a systemd timer, for example:

    */5 * * * *  python -m app.jobs send-emails    # deliver queued emails and automatic retries
    0 * * * *    python -m app.jobs reminders      # queue due reminders (at most one per issue per studio day)

To check the email setup:

    python -m app.jobs test-email you@example.com   # shows the settings in use and sends one test email
"""
import logging
import sys

from app.core.db import session
from app.services import emails


def main(argv: list[str]) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    cmd = argv[1] if len(argv) > 1 else ""
    if cmd == "test-email":
        return test_email(argv[2] if len(argv) > 2 else "")
    with session() as db:
        if cmd == "send-emails":
            print(emails.send_due(db))
        elif cmd == "reminders":
            print(emails.run_reminders(db))
            print(emails.send_due(db))
        else:
            print(__doc__)
            return 2
    return 0


def test_email(to: str) -> int:
    from app.core.config import get_settings
    s = get_settings()
    pw = s.smtp_password
    print("Email settings in use (from .env in this folder):")
    print(f"  SMTP_HOST       = {s.smtp_host or '(missing)'}")
    print(f"  SMTP_PORT       = {s.smtp_port} ({'SSL' if s.smtp_port == 465 else 'STARTTLS' if s.smtp_starttls else 'no TLS'})")
    print(f"  SMTP_LOGIN      = {s.smtp_login or '(missing)'}")
    print(f"  SMTP_PASSWORD   = {(pw[:4] + '…' + pw[-2:] + f' ({len(pw)} characters)') if pw else '(missing)'}")
    print(f"  MAIL_FROM_EMAIL = {s.mail_from_email or '(missing)'}")
    print(f"  MAIL_FROM_NAME  = {s.mail_from_name}")
    print(f"  Mode            = {s.email_mode}")
    if s.email_mode != "smtp":
        print("\nNot sending: fill in the missing values above in .env, then run this again.")
        return 1
    if not to or "@" not in to:
        print("\nGive an address to send the test to: python -m app.jobs test-email you@example.com")
        return 2
    print(f"\nSending a test email to {to} ...")
    try:
        emails._deliver(to, "", "FC Group Studio Sample Desk – test email",
                        "This is a test email from the Studio Sample Desk. If you can read it, email is set up correctly.")
    except Exception as x:  # noqa: BLE001
        print("FAILED: " + emails.explain_smtp_error(x))
        return 1
    print("Sent. Check the inbox (and the spam folder). If it does not arrive, look at the Brevo dashboard: Transactional > Logs.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
