import imaplib
import email
import json
import time
import os
import requests
from email.header import decode_header

# ── Secrets from environment variables ───────────────────
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID")
GMAIL_USER = os.environ.get("SENDER_EMAIL")
GMAIL_PASSWORD = os.environ.get("EMAIL_APP_PASSWORD")
SENT_LEADS_FILE = "sent_leads.json"

# ── Send Telegram message ─────────────────────────────────


def send_telegram(message):
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": message,
        "parse_mode": "HTML"
    }
    try:
        requests.post(url, json=payload, timeout=10)
    except Exception as e:
        print(f"Telegram error: {e}")

# ── Load sent leads ───────────────────────────────────────


def load_sent_leads():
    if not os.path.exists(SENT_LEADS_FILE):
        print(f"No {SENT_LEADS_FILE} found. Waiting...")
        return []
    with open(SENT_LEADS_FILE, "r") as f:
        return json.load(f)

# ── Check Gmail inbox ─────────────────────────────────────


def check_inbox(sent_leads):
    if not sent_leads:
        return

    lead_emails = {lead["email"].lower(): lead for lead in sent_leads}

    try:
        mail = imaplib.IMAP4_SSL("imap.gmail.com")
        mail.login(GMAIL_USER, GMAIL_PASSWORD)
        mail.select("inbox")

        # Search for unseen emails
        status, messages = mail.search(None, "UNSEEN")
        if status != "OK":
            return

        email_ids = messages[0].split()
        if not email_ids or email_ids == [b""]:
            print("No new emails.")
            return

        print(f"Found {len(email_ids)} new email(s)")

        for email_id in email_ids:
            status, msg_data = mail.fetch(email_id, "(RFC822)")
            if status != "OK":
                continue

            raw_email = msg_data[0][1]
            msg = email.message_from_bytes(raw_email)

            # Get sender email
            from_header = msg.get("From", "")
            sender_email = ""
            if "<" in from_header:
                sender_email = from_header.split(
                    "<")[1].replace(">", "").strip().lower()
            else:
                sender_email = from_header.strip().lower()

            # Get subject
            subject_header = msg.get("Subject", "No Subject")
            decoded_subject = decode_header(subject_header)
            subject = ""
            for part, encoding in decoded_subject:
                if isinstance(part, bytes):
                    subject += part.decode(encoding or "utf-8",
                                           errors="ignore")
                else:
                    subject += part

            print(f"Email from: {sender_email} | Subject: {subject}")

            # Check if sender is one of our leads
            if sender_email in lead_emails:
                lead = lead_emails[sender_email]
                message = (
                    f"🥩 <b>Lead Reply Alert!</b>\n\n"
                    f"🏢 <b>Company:</b> {lead['company']}\n"
                    f"📧 <b>Email:</b> {sender_email}\n"
                    f"⭐ <b>Score:</b> {lead['score']}/10\n"
                    f"📨 <b>Subject:</b> {subject}\n\n"
                    f"Go reply to them now! 🚀"
                )
                send_telegram(message)
                print(f"Telegram alert sent for {lead['company']}")

        mail.logout()

    except Exception as e:
        print(f"IMAP error: {e}")

# ── Main loop ─────────────────────────────────────────────


def main():
    print("🥩 Beef Leads Reply Watcher started...")
    send_telegram(
        "🥩 <b>Reply Watcher is now running!</b>\nI'll notify you when leads reply to your emails.")

    while True:
        print("Checking inbox...")
        sent_leads = load_sent_leads()
        check_inbox(sent_leads)
        print("Sleeping 60 seconds...\n")
        time.sleep(60)


if __name__ == "__main__":
    main()
