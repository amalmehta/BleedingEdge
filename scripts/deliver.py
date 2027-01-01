"""Sends the composed email (site/email.json) through Gmail's own mail server, from you to you.

    python3 scripts/deliver.py send      # exit 0: sent, or today's email was already in the mailbox
    python3 scripts/deliver.py arrived   # prints ARRIVED or NOT ARRIVED; sends nothing

Why (2027-01-01): the email used to leave through a Claude task's Gmail connector, which only exists where
Claude runs. The morning now runs on GitHub (.github/workflows/daily.yml), so that it doesn't wait for the Mac or
for Claude, and a workflow can only send mail the ordinary way. It signs in with a Gmail app password, which
the workflow passes in from the repo's secrets: GMAIL_ADDRESS and GMAIL_APP_PASSWORD. Neither is ever printed.

One address only: the email goes to the address it's sent from, with no cc or bcc, and nothing else is sent.

Before sending it looks in the mailbox for today's email. The Mac's own task can still send when GitHub
didn't, and a run can be started twice; the workflow's memory (scripts/relay.py) wouldn't know about either.
It reads subjects and dates of mail from you with "BleedingEdge" in the subject, nothing else.

Standard library only.
"""
import email
import email.utils
import imaplib
import json
import os
import re
import smtplib
import subprocess
import sys
import time
from datetime import date, timedelta
from email.message import EmailMessage
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
EMAIL = HERE / "site" / "email.json"
ZONE = "America/Los_Angeles"
TRIES = 3
GAP = 20                     # seconds between tries
DAILY = ("BleedingEdge: ", "BleedingEdge, ")     # the daily email's subjects; not "Re: ", "Missed: " or "BleedingEdge feedback"


def today():
    out = subprocess.run(["date", "+%Y-%m-%d"], env=dict(os.environ, TZ=ZONE), stdout=subprocess.PIPE, check=True)
    return out.stdout.decode().strip()


def local_day(header):
    """The Pacific date of a message's Date header, or "" if it can't be read."""
    try:
        at = email.utils.parsedate_to_datetime(header).timestamp()
    except (TypeError, ValueError):
        return ""
    out = subprocess.run(["date", "-d", "@%d" % at, "+%Y-%m-%d"], env=dict(os.environ, TZ=ZONE), stdout=subprocess.PIPE)
    if out.returncode != 0:                          # macOS spells it differently
        out = subprocess.run(["date", "-r", "%d" % at, "+%Y-%m-%d"], env=dict(os.environ, TZ=ZONE), stdout=subprocess.PIPE)
    return out.stdout.decode().strip()


def is_todays(subject, date_header, day):
    return subject.startswith(DAILY) and local_day(date_header) == day


def all_mail(box):
    """Gmail's "All Mail" folder, whatever language the account is in."""
    for line in box.list()[1]:
        m = re.match(rb'\((?P<flags>[^)]*)\) "[^"]*" (?P<name>.+)', line or b"")
        if m and rb"\All" in m["flags"]:
            return m["name"].decode()
    return "INBOX"


def arrived(address, password, day, connect=imaplib.IMAP4_SSL):
    """Whether today's daily email is already in the mailbox."""
    box = connect("imap.gmail.com", 993, timeout=30)
    try:
        box.login(address, password)
        box.select(all_mail(box), readonly=True)
        since = (date.fromisoformat(day) - timedelta(days=1)).strftime("%d-%b-%Y")
        found = box.search(None, "FROM", '"%s"' % address, "SUBJECT", '"BleedingEdge"', "SINCE", since)[1][0].split()
        for num in found[-20:]:
            raw = box.fetch(num, "(BODY.PEEK[HEADER.FIELDS (SUBJECT DATE)])")[1][0][1]
            head = email.message_from_bytes(raw)
            subject = str(email.header.make_header(email.header.decode_header(head.get("Subject", ""))))
            if is_todays(subject, head.get("Date", ""), day):
                return True
        return False
    finally:
        try:
            box.logout()
        except Exception:
            pass


def message(mail, address):
    msg = EmailMessage()
    msg["From"] = msg["To"] = address
    msg["Subject"] = mail["subject"]
    msg["Date"] = email.utils.formatdate(localtime=False)
    msg["Message-ID"] = email.utils.make_msgid(domain="bleedingedge.invalid")
    msg.set_content(mail["text"])
    msg.add_alternative(mail["html"], subtype="html")
    return msg


def send(mail, address, password, day, connect=smtplib.SMTP_SSL, check=arrived, sleep=time.sleep):
    """0: sent, or already there. 3: nothing to send. 1: failed, and why (never the address or password)."""
    if mail.get("date") != day:
        print("NOT SENT: the composed email is for %s, not today" % mail.get("date"))
        return 1
    if not mail.get("send"):
        print("nothing to send today")
        return 3
    try:
        if check(address, password, day):
            print("ALREADY ARRIVED: today's email is in the mailbox, so nothing was sent")
            return 0
    except Exception as e:                           # the look is a guard, never a reason to miss the email
        print("note: couldn't look in the mailbox first (%s)" % type(e).__name__)
    msg = message(mail, address)
    for k in range(1, TRIES + 1):
        try:
            with connect("smtp.gmail.com", 465, timeout=30) as server:
                server.login(address, password)
                server.send_message(msg, from_addr=address, to_addrs=[address])
            print("SENT: %s" % mail["subject"])
            return 0
        except smtplib.SMTPAuthenticationError:
            print("NOT SENT: Gmail refused the sign-in. The app password in the repo's secrets is wrong or was revoked.")
            return 1
        except (smtplib.SMTPException, OSError) as e:
            print("try %d of %d failed: %s" % (k, TRIES, type(e).__name__))
            if k < TRIES:
                sleep(GAP)
    print("NOT SENT: Gmail's server didn't take the email in %d tries" % TRIES)
    return 1


def main(argv):
    address, password = os.environ.get("GMAIL_ADDRESS", ""), os.environ.get("GMAIL_APP_PASSWORD", "").replace(" ", "")
    if not address or not password:
        print("NOT SENT: GMAIL_ADDRESS and GMAIL_APP_PASSWORD aren't both set in the repo's secrets")
        return 1
    if argv == ["arrived"]:
        print("ARRIVED" if arrived(address, password, today()) else "NOT ARRIVED")
        return 0
    if argv == ["send"]:
        return send(json.loads(EMAIL.read_text()), address, password, today())
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
