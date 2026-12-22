"""The SMTP/IMAP mailbox (Zoho, or any provider with an app password), tested against stand-in servers."""
import os
import unittest
from datetime import datetime, timedelta, timezone
from email import message_from_bytes, policy
from email.message import EmailMessage
from unittest.mock import patch

import adapters

ME = "growth@sprinto-demo.in"
IST = timezone(timedelta(hours=5, minutes=30))


class FakeSMTP:
    def __init__(self, log, fail=None):
        self.log, self.fail = log, fail

    def login(self, user, password):
        if self.fail:
            raise self.fail
        self.log.append(("login", user))

    def send_message(self, msg):
        self.log.append(("send", msg))

    def quit(self):
        self.log.append(("quit",))


class FakeIMAP:
    """An inbox holding raw messages by UID."""

    def __init__(self, messages, log):
        self.messages, self.log = messages, log

    def login(self, user, password):
        self.log.append(("imap-login", user))

    def select(self, mailbox, readonly=False):
        self.log.append(("select", mailbox, readonly))
        return "OK", [str(len(self.messages)).encode()]

    def uid(self, command, *args):
        if command == "search":
            return "OK", [" ".join(str(u) for u in self.messages).encode()]
        if command == "fetch":
            uid = int(args[0])
            self.log.append(("fetch", uid))
            return "OK", [(f"{uid} (UID {uid} BODY[] {{1}}".encode(), self.messages[uid]), b")"]
        raise AssertionError(command)

    def logout(self):
        self.log.append(("logout",))


def mail(sender, subject, body, message_id, in_reply_to="", references="", auto=False):
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"], msg["Message-ID"] = sender, ME, subject, message_id
    if in_reply_to:
        msg["In-Reply-To"] = in_reply_to
    if references:
        msg["References"] = references
    if auto:
        msg["Auto-Submitted"] = "auto-replied"
    msg.set_content(body)
    return msg.as_bytes()


class MailboxTests(unittest.TestCase):
    def setUp(self):
        self.log, self.inbox = [], {}
        self.box = adapters.EmailMailbox(ME, "app-password", "smtp.zoho.in", "imap.zoho.in",
                                         smtp=lambda: FakeSMTP(self.log), imap=lambda: FakeIMAP(self.inbox, self.log))

    def sent(self):
        return [entry[1] for entry in self.log if entry[0] == "send"]

    # ---- sending

    def test_first_email_is_sent_from_the_account_and_starts_a_thread(self):
        result = self.box.send("info@dayoneconsulting.in", "Compliance at Acme", "Hi Jane", "draft1:outreach")
        msg = self.sent()[0]
        self.assertEqual(msg["From"], ME)
        self.assertEqual(msg["To"], "info@dayoneconsulting.in")
        self.assertEqual(msg["Message-ID"], adapters.message_id_for("draft1:outreach"))
        self.assertEqual(result, {"message_id": msg["Message-ID"], "thread_ref": msg["Message-ID"]})

    def test_a_follow_up_threads_under_the_first_email(self):
        root = adapters.message_id_for("draft1:outreach")
        result = self.box.send("info@dayoneconsulting.in", "Re: Compliance at Acme", "Times", "thread1:propose:1", root)
        msg = self.sent()[0]
        self.assertEqual(msg["In-Reply-To"], root)
        self.assertEqual(msg["References"], root)
        self.assertEqual(result["thread_ref"], root)

    def test_a_calendar_invite_is_attached_when_given(self):
        self.box.send("info@dayoneconsulting.in", "Re: x", "Booked", "thread1:confirm", invite="BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n")
        parts = [p for p in self.sent()[0].iter_attachments()]
        self.assertEqual(parts[0].get_content_type(), "text/calendar")
        self.assertEqual(parts[0].get_filename(), "invite.ics")

    def test_a_refused_login_is_permanent_and_says_what_to_check(self):
        import smtplib
        box = adapters.EmailMailbox(ME, "wrong", "smtp.zoho.in", "imap.zoho.in",
                                    smtp=lambda: FakeSMTP(self.log, smtplib.SMTPAuthenticationError(535, b"bad")),
                                    imap=lambda: FakeIMAP({}, self.log))
        with self.assertRaises(adapters.PermanentError) as raised:
            box.send("info@dayoneconsulting.in", "s", "b", "k")
        self.assertIn("app password", str(raised.exception))

    def test_a_timeout_is_transient(self):
        box = adapters.EmailMailbox(ME, "pw", "smtp.zoho.in", "imap.zoho.in",
                                    smtp=lambda: FakeSMTP(self.log, TimeoutError()), imap=lambda: FakeIMAP({}, self.log))
        with self.assertRaises(adapters.TransientError):
            box.send("info@dayoneconsulting.in", "s", "b", "k")

    # ---- reading replies

    def test_a_reply_to_any_of_our_emails_is_returned_without_the_quoted_text(self):
        ours = [adapters.message_id_for("draft1:outreach"), adapters.message_id_for("thread1:propose:1")]
        self.inbox[7] = mail("Bot <info@dayoneconsulting.in>", "Re: Compliance at Acme",
                             "Tuesday works.\n\nOn Mon, someone wrote:\n> old text", "<r1@dayone>", in_reply_to=ours[1])
        replies = self.box.fetch_replies(ours[0], message_ids=ours, subject="Compliance at Acme")
        self.assertEqual(replies, [{"id": "<r1@dayone>", "text": "Tuesday works.", "auto": False}])
        self.assertIn(("select", "INBOX", True), self.log)          # read-only: never marks mail as read

    def test_our_own_and_unrelated_mail_is_ignored(self):
        root = adapters.message_id_for("draft1:outreach")
        self.inbox[1] = mail(ME, "Re: Compliance at Acme", "our copy", "<own@x>", in_reply_to=root)
        self.inbox[2] = mail("news@other.com", "Weekly digest", "hello", "<n@x>")
        self.assertEqual(self.box.fetch_replies(root, message_ids=[root], subject="Compliance at Acme"), [])

    def test_a_reply_without_threading_headers_is_matched_by_subject(self):
        root = adapters.message_id_for("draft1:outreach")
        self.inbox[3] = mail("info@dayoneconsulting.in", "RE: Compliance at Acme", "Interested!", "<r2@x>")
        replies = self.box.fetch_replies(root, message_ids=[root], subject="Compliance at Acme")
        self.assertEqual([r["text"] for r in replies], ["Interested!"])

    def test_an_automatic_reply_is_marked(self):
        root = adapters.message_id_for("draft1:outreach")
        self.inbox[4] = mail("info@dayoneconsulting.in", "Out of office", "Away", "<a@x>", in_reply_to=root, auto=True)
        self.assertTrue(self.box.fetch_replies(root, message_ids=[root], subject="Compliance at Acme")[0]["auto"])

    def test_each_message_is_downloaded_once_across_polls(self):
        root = adapters.message_id_for("draft1:outreach")
        self.inbox[5] = mail("info@dayoneconsulting.in", "Re: Compliance at Acme", "Yes", "<r5@x>", in_reply_to=root)
        self.box.fetch_replies(root, message_ids=[root], subject="Compliance at Acme")
        self.box.fetch_replies(root, message_ids=[root], subject="Compliance at Acme")
        self.assertEqual([e for e in self.log if e[0] == "fetch"], [("fetch", 5)])


class ConnectionTests(unittest.TestCase):
    """How the real mailbox opens its SMTP connection (port 465 is blocked on some networks; 587 is not)."""

    def connections(self, env):
        opened = []

        class Plain:
            def __init__(self, host, port, timeout=None):
                opened.append(("plain", host, port))

            def ehlo(self):
                pass

            def starttls(self, context=None):
                opened.append(("starttls",))

            def login(self, user, password):
                pass

            def send_message(self, msg):
                opened.append(("sent",))

            def quit(self):
                pass

        class Wrapped(Plain):
            def __init__(self, host, port, timeout=None, context=None):
                opened.append(("ssl", host, port))

        with patch.dict(os.environ, {**ChoosingTests.ENV, **env}, clear=True), \
             patch.object(adapters, "google_ready", return_value=False), \
             patch.object(adapters.smtplib, "SMTP", Plain), patch.object(adapters.smtplib, "SMTP_SSL", Wrapped):
            adapters.mailbox().send("info@dayoneconsulting.in", "s", "b", "k")
        return opened

    def test_sending_uses_port_587_with_starttls_by_default(self):
        self.assertEqual(self.connections({}), [("plain", "smtp.zoho.in", 587), ("starttls",), ("sent",)])

    def test_port_465_opens_an_encrypted_connection_directly(self):
        self.assertEqual(self.connections({"MAIL_SMTP_PORT": "465"}), [("ssl", "smtp.zoho.in", 465), ("sent",)])


class InviteTests(unittest.TestCase):
    def test_invite_is_a_valid_calendar_request_in_utc(self):
        start = datetime(2026, 12, 23, 10, 0, tzinfo=IST)
        ics = adapters.calendar_invite(start, start + timedelta(minutes=30), "Sprinto × Acme",
                                       ME, "info@dayoneconsulting.in", "thread1:book")
        self.assertTrue(ics.startswith("BEGIN:VCALENDAR\r\n"))
        self.assertIn("METHOD:REQUEST\r\n", ics)
        self.assertIn("DTSTART:20261223T043000Z\r\n", ics)            # 10:00 IST
        self.assertIn("DTEND:20261223T050000Z\r\n", ics)
        self.assertIn("ATTENDEE;RSVP=TRUE:mailto:info@dayoneconsulting.in\r\n", ics)
        self.assertIn("ORGANIZER:mailto:" + ME, ics)
        self.assertTrue(ics.endswith("END:VCALENDAR\r\n"))


    def test_invite_carries_the_video_link(self):
        start = datetime(2026, 12, 23, 10, 0, tzinfo=IST)
        link = "https://meet.jit.si/Sprinto-Acme-1a2b3c4d"
        ics = adapters.calendar_invite(start, start + timedelta(minutes=30), "Sprinto × Acme",
                                       ME, "info@dayoneconsulting.in", "thread1:book", link)
        self.assertIn(f"LOCATION:{link}\r\n", ics)
        self.assertIn(f"URL:{link}\r\n", ics)
        self.assertIn("DESCRIPTION:Join the video call: " + link, ics)

class ChoosingTests(unittest.TestCase):
    ENV = {"MAIL_ADDRESS": ME, "MAIL_PASSWORD": "pw", "MAIL_SMTP_HOST": "smtp.zoho.in", "MAIL_IMAP_HOST": "imap.zoho.in"}

    def test_email_settings_select_the_email_mailbox(self):
        with patch.dict(os.environ, self.ENV), patch.object(adapters, "google_ready", return_value=False):
            box = adapters.mailbox()
            self.assertIsInstance(box, adapters.EmailMailbox)
            self.assertTrue(box.connected)
            self.assertEqual(adapters.status()["email"], {"connected": True, "address": ME, "provider": "zoho"})
            self.assertEqual((adapters.status()["mail"], adapters.status()["mail_address"]), ("Zoho Mail", ME))

    def test_a_gmail_app_password_mailbox_is_shown_as_gmail(self):
        env = {"MAIL_ADDRESS": "agent@gmail.com", "MAIL_PASSWORD": "pw",
               "MAIL_SMTP_HOST": "smtp.gmail.com", "MAIL_IMAP_HOST": "imap.gmail.com"}
        with patch.dict(os.environ, env, clear=True), patch.object(adapters, "google_ready", return_value=False):
            self.assertEqual(adapters.mailbox().name, "gmail")
            self.assertEqual((adapters.status()["mail"], adapters.status()["mail_address"]), ("Gmail", "agent@gmail.com"))

    def test_without_settings_the_test_outbox_is_used(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(adapters, "google_ready", return_value=False):
            self.assertIsInstance(adapters.mailbox(), adapters.LocalMailbox)
            self.assertFalse(adapters.status()["email"]["connected"])
            self.assertEqual(adapters.status()["mail"], "")


if __name__ == "__main__":
    unittest.main()
