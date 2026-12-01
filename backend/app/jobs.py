"""Scheduled jobs. Run from cron or a systemd timer, for example:

    */5 * * * *  python -m app.jobs send-emails    # deliver queued emails and automatic retries
    0 * * * *    python -m app.jobs reminders      # queue due reminders (at most one per issue per studio day)
"""
import logging
import sys

from app.core.db import session
from app.services import emails


def main(argv: list[str]) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    cmd = argv[1] if len(argv) > 1 else ""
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


if __name__ == "__main__":
    sys.exit(main(sys.argv))
