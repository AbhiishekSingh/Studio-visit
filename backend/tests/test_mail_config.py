"""Email uses the same SMTP settings as the ABG Customer Follow-Up app (SMTP_HOST, SMTP_LOGIN, ...)."""
from app.core.config import Settings
from app.services import emails


def test_reads_follow_up_app_variable_names(monkeypatch):
    for k, v in {"SMTP_HOST": "smtp-relay.brevo.com", "SMTP_PORT": "587", "SMTP_LOGIN": "relay-login",
                 "SMTP_PASSWORD": "relay-secret", "MAIL_FROM_EMAIL": "followup@fcgroup.example", "MAIL_FROM_NAME": "FC Group"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("FCV_EMAIL_BACKEND", raising=False)
    s = Settings(_env_file=None)
    assert (s.smtp_host, s.smtp_port, s.smtp_login, s.mail_from_email) == ("smtp-relay.brevo.com", 587, "relay-login", "followup@fcgroup.example")
    assert s.email_mode == "smtp"
    monkeypatch.setenv("SMTP_HOST", "")
    assert Settings(_env_file=None).email_mode == "unconfigured"


def test_smtp_send_uses_starttls_login_and_cc(monkeypatch):
    sent = {}

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            sent["server"] = (host, port)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def starttls(self, context=None):
            sent["tls"] = True

        def login(self, user, pw):
            sent["login"] = (user, pw)

        def send_message(self, msg, from_addr, to_addrs):
            sent["from"], sent["to"], sent["header_from"] = from_addr, to_addrs, msg["From"]

    s = Settings(_env_file=None, SMTP_HOST="smtp-relay.brevo.com", SMTP_LOGIN="relay-login", SMTP_PASSWORD="relay-secret",
                 MAIL_FROM_EMAIL="followup@fcgroup.example", MAIL_FROM_NAME="FC Group", FCV_EMAIL_BACKEND="auto")
    monkeypatch.setattr(emails, "get_settings", lambda: s)
    monkeypatch.setattr(emails.smtplib, "SMTP", FakeSMTP)
    emails._deliver("buyer@shop.example", "manager@fcgroup.example", "Subject", "Body")
    assert sent["server"] == ("smtp-relay.brevo.com", 587) and sent["tls"] and sent["login"] == ("relay-login", "relay-secret")
    assert sent["from"] == "followup@fcgroup.example" and sent["to"] == ["buyer@shop.example", "manager@fcgroup.example"]
    assert sent["header_from"] == "FC Group <followup@fcgroup.example>"


def test_unconfigured_email_stays_queued_and_errors_explain_the_fix(monkeypatch):
    import smtplib
    s = Settings(_env_file=None, SMTP_HOST="smtp-relay.brevo.com", SMTP_LOGIN="relay-login", SMTP_PASSWORD="relay-secret",
                 MAIL_FROM_EMAIL="followup@fcgroup.example", FCV_EMAIL_BACKEND="auto")
    monkeypatch.setattr(emails, "get_settings", lambda: s)
    msg = emails.explain_smtp_error(smtplib.SMTPAuthenticationError(535, b"Authentication failed"))
    assert "SMTP_LOGIN" in msg and "SMTP key" in msg
    assert "verified sender" in emails.explain_smtp_error(smtplib.SMTPSenderRefused(550, b"not allowed", "followup@fcgroup.example"))
    assert "port 587" in emails.explain_smtp_error(TimeoutError("timed out"))


def test_port_465_uses_ssl(monkeypatch):
    used = {}

    class FakeSSL:
        def __init__(self, host, port, timeout, context=None):
            used["ssl"] = (host, port)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def starttls(self, context=None):
            used["starttls"] = True

        def login(self, u, p):
            used["login"] = u

        def send_message(self, msg, from_addr, to_addrs):
            used["to"] = to_addrs

    s = Settings(_env_file=None, SMTP_HOST="smtp.example", SMTP_PORT="465", SMTP_LOGIN="u", SMTP_PASSWORD="p",
                 MAIL_FROM_EMAIL="a@example.com", FCV_EMAIL_BACKEND="auto")
    monkeypatch.setattr(emails, "get_settings", lambda: s)
    monkeypatch.setattr(emails.smtplib, "SMTP_SSL", FakeSSL)
    emails._deliver("b@example.com", "", "S", "B")
    assert used["ssl"] == ("smtp.example", 465) and "starttls" not in used and used["to"] == ["b@example.com"]
