"""Sending the composed email through Gmail's server: to one address, once a day."""
import importlib.util
import smtplib
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "scripts" / "deliver.py"
spec = importlib.util.spec_from_file_location("deliver", SRC)
d = importlib.util.module_from_spec(spec)
spec.loader.exec_module(d)

DAY = "2027-01-05"
ME = "me@example.com"
MAIL = {"date": DAY, "send": True, "subject": "BleedingEdge: Give your agent written limits", "text": "plain words",
        "html": "<p>styled words</p>"}


class Server:
    """Gmail's mail server, as far as the script uses it."""
    def __init__(self, fail=()):
        self.fail, self.sent, self.logins = list(fail), [], 0

    def __call__(self, host, port, timeout):
        assert (host, port) == ("smtp.gmail.com", 465)
        return self

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def login(self, address, password):
        self.logins += 1
        if self.fail:
            raise self.fail.pop(0)

    def send_message(self, msg, from_addr, to_addrs):
        self.sent.append((msg, from_addr, to_addrs))


def go(mail=MAIL, server=None, there=False, **how):
    server = server or Server()
    code = d.send(mail, ME, "pw-9x7", DAY, connect=server, check=lambda *a: there, sleep=lambda s: None, **how)
    return code, server


def test_the_email_goes_to_its_own_address_only_with_both_versions():
    code, server = go()
    (msg, sender, to), = server.sent
    assert code == 0 and sender == ME and to == [ME]
    assert msg["To"] == ME and msg["Cc"] is None and msg["Bcc"] is None and msg["Subject"] == MAIL["subject"]
    plain, html = msg.iter_parts()
    assert plain.get_content().strip() == "plain words" and html.get_content().strip() == "<p>styled words</p>"


def test_nothing_is_sent_twice_or_for_another_day_or_on_a_quiet_day(capsys):
    code, server = go(there=True)
    assert code == 0 and not server.sent and "ALREADY ARRIVED" in capsys.readouterr().out
    code, server = go(MAIL | {"date": "2027-01-04"})
    assert code == 1 and not server.sent and not server.logins
    code, server = go(MAIL | {"send": False})
    assert code == 3 and not server.sent and not server.logins


def test_a_mailbox_that_cant_be_read_never_stops_the_email(capsys):
    def broken(*a):
        raise OSError("imap is down")
    server = Server()
    assert d.send(MAIL, ME, "pw-9x7", DAY, connect=server, check=broken, sleep=lambda s: None) == 0 and len(server.sent) == 1
    assert "couldn't look in the mailbox" in capsys.readouterr().out


def test_a_dropped_connection_is_tried_again_and_a_refused_password_is_not(capsys):
    code, server = go(server=Server(fail=[OSError("reset"), smtplib.SMTPServerDisconnected()]))
    assert code == 0 and server.logins == 3 and len(server.sent) == 1
    code, server = go(server=Server(fail=[smtplib.SMTPAuthenticationError(535, b"no")] * 3))
    out = capsys.readouterr().out
    assert code == 1 and server.logins == 1 and "app password" in out
    assert ME not in out and "pw-9x7" not in out                    # a public log never shows either


def test_only_the_daily_email_dated_today_in_pacific_time_counts_as_arrived():
    assert d.is_todays("BleedingEdge: Give your agent written limits", "Tue, 05 Jan 2027 14:12:00 +0000", DAY)
    assert d.is_todays("BleedingEdge, 5 Jan: 8 updates", "Tue, 05 Jan 2027 06:40:00 -0800", DAY)
    assert not d.is_todays("BleedingEdge: yesterday's", "Tue, 05 Jan 2027 05:00:00 +0000", DAY)       # 9 pm on the 4th, Pacific
    for other in ("Re: BleedingEdge: Give your agent written limits", "Missed: today's BleedingEdge email",
                  "BleedingEdge feedback: less · grasp planning"):
        assert not d.is_todays(other, "Tue, 05 Jan 2027 14:12:00 +0000", DAY)


class Box:
    """Gmail over IMAP: one folder of messages, each (subject, date)."""
    def __init__(self, mail):
        self.mail, self.asked = mail, None

    def __call__(self, host, port, timeout):
        return self

    def login(self, *a): pass
    def logout(self): pass

    def list(self):
        return "OK", [b'(\\HasNoChildren) "/" "INBOX"', b'(\\All \\HasNoChildren) "/" "[Gmail]/Alle Nachrichten"']

    def select(self, name, readonly):
        assert readonly and name == '"[Gmail]/Alle Nachrichten"'

    def search(self, charset, *criteria):
        self.asked = criteria
        return "OK", [b" ".join(str(i).encode() for i in range(len(self.mail)))]

    def fetch(self, num, what):
        subject, when = self.mail[int(num)]
        return "OK", [(b"x", ("Subject: %s\r\nDate: %s\r\n\r\n" % (subject, when)).encode())]


def test_the_look_in_the_mailbox_reads_headers_of_your_own_bleedingedge_mail():
    box = Box([("Re: BleedingEdge: an older reply", "Mon, 04 Jan 2027 20:00:00 -0800"),
               ("BleedingEdge: today's", "Tue, 05 Jan 2027 06:41:00 -0800")])
    assert d.arrived(ME, "pw-9x7", DAY, connect=box)
    assert box.asked == ("FROM", '"%s"' % ME, "SUBJECT", '"BleedingEdge"', "SINCE", "04-Jan-2027")
    assert not d.arrived(ME, "pw-9x7", DAY, connect=Box([("BleedingEdge: yesterday's", "Mon, 04 Jan 2027 06:41:00 -0800")]))
