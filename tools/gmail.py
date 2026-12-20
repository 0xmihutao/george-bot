#!/usr/bin/env python3
"""Read-only Gmail access for George, supporting multiple accounts.

Usage (run from the repo root with the venv):
  .venv/bin/python tools/gmail.py auth <account> [--email ADDR] [--drive] [--calendar] [--credentials FILE]  # one-time browser sign-in
  .venv/bin/python tools/gmail.py accounts                       # list authorized accounts
  .venv/bin/python tools/gmail.py search <account> "<query>" [-n 20]
  .venv/bin/python tools/gmail.py read <account> <message_id>
  .venv/bin/python tools/gmail.py attachments <account> <message_id> <out_dir>

<account> is a short nickname you choose (e.g. personal, work).
Credentials: secrets/credentials.json by default; pass --credentials to use another
OAuth client file (e.g. secrets/credentials2.json for a different Cloud project). Tokens: secrets/tokens/<account>.json.
"""
import argparse
import base64
import json
import os
import sys
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]
DRIVE_SCOPE = "https://www.googleapis.com/auth/drive.readonly"
CALENDAR_SCOPE = "https://www.googleapis.com/auth/calendar.events"  # read/write events (tools/gcal.py)
ROOT = Path(__file__).resolve().parent.parent
CREDS = ROOT / "secrets" / "credentials.json"
TOKENS = ROOT / "secrets" / "tokens"


def token_path(account):
    return TOKENS / f"{account}.json"


def save_token(account, creds):
    TOKENS.mkdir(parents=True, exist_ok=True)
    p = token_path(account)
    p.write_text(creds.to_json())
    os.chmod(p, 0o600)


def credentials(account):
    p = token_path(account)
    if not p.exists():
        sys.exit(f"No token for '{account}'. Run: tools/gmail.py auth {account}")
    creds = Credentials.from_authorized_user_file(str(p))  # use the scopes the token was granted
    if not creds.valid:
        if creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
            except Exception as e:
                sys.exit(f"Token for '{account}' could not be refreshed ({e}). Re-run: tools/gmail.py auth {account}")
            save_token(account, creds)
        else:
            sys.exit(f"Token for '{account}' is invalid. Re-run: tools/gmail.py auth {account}")
    return creds


def service(account, api="gmail", version="v1"):
    return build(api, version, credentials=credentials(account), cache_discovery=False)


def cmd_auth(a):
    flow = InstalledAppFlow.from_client_secrets_file(str(a.credentials or CREDS), SCOPES + ([DRIVE_SCOPE] if a.drive else []) + ([CALENDAR_SCOPE] if a.calendar else []))
    extra = {"login_hint": a.email} if a.email else {}
    creds = flow.run_local_server(port=0, prompt="consent select_account", **extra)
    email = build("gmail", "v1", credentials=creds, cache_discovery=False).users().getProfile(userId="me").execute()["emailAddress"]
    if a.email and email.lower() != a.email.lower():
        sys.exit(f"Signed in as {email}, expected {a.email}. Token NOT saved; try again and pick {a.email}.")
    save_token(a.account, creds)
    print(f"Authorized '{a.account}' as {email}")


def cmd_accounts(a):
    for p in sorted(TOKENS.glob("*.json")) if TOKENS.exists() else []:
        try:
            email = service(p.stem).users().getProfile(userId="me").execute()["emailAddress"]
        except SystemExit as e:
            email = f"(error: {e})"
        print(f"{p.stem}\t{email}")


def headers(msg):
    return {h["name"].lower(): h["value"] for h in msg["payload"].get("headers", [])}


def cmd_search(a):
    svc = service(a.account)
    res = svc.users().messages().list(userId="me", q=a.query, maxResults=a.n).execute()
    for m in res.get("messages", []):
        msg = svc.users().messages().get(userId="me", id=m["id"], format="metadata",
                                         metadataHeaders=["From", "Subject", "Date"]).execute()
        h = headers(msg)
        print(json.dumps({"id": m["id"], "date": h.get("date"), "from": h.get("from"),
                          "subject": h.get("subject"), "snippet": msg.get("snippet")}))


def walk(part):
    yield part
    for p in part.get("parts", []) or []:
        yield from walk(p)


def decode(data):
    return base64.urlsafe_b64decode(data.encode()).decode("utf-8", errors="replace")


def cmd_read(a):
    msg = service(a.account).users().messages().get(userId="me", id=a.message_id, format="full").execute()
    h = headers(msg)
    for k in ("date", "from", "to", "subject"):
        print(f"{k.title()}: {h.get(k, '')}")
    parts = list(walk(msg["payload"]))
    body = next((p for p in parts if p.get("mimeType") == "text/plain" and p.get("body", {}).get("data")), None) \
        or next((p for p in parts if p.get("mimeType") == "text/html" and p.get("body", {}).get("data")), None)
    print()
    print(decode(body["body"]["data"]) if body else "(no text body)")
    atts = [p["filename"] for p in parts if p.get("filename")]
    if atts:
        print("\nAttachments:", ", ".join(atts))


def cmd_attachments(a):
    svc = service(a.account)
    msg = svc.users().messages().get(userId="me", id=a.message_id, format="full").execute()
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for p in walk(msg["payload"]):
        if not p.get("filename"):
            continue
        b = p.get("body", {})
        data = b.get("data") or svc.users().messages().attachments().get(
            userId="me", messageId=a.message_id, id=b["attachmentId"]).execute()["data"]
        dest = out / Path(p["filename"]).name
        dest.write_bytes(base64.urlsafe_b64decode(data.encode()))
        print(dest)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("auth"); s.add_argument("account"); s.add_argument("--credentials", help="OAuth client JSON (default secrets/credentials.json)"); s.add_argument("--email", help="expected Google address; preselects it and rejects any other"); s.add_argument("--drive", action="store_true", help="also grant read-only Google Drive access"); s.add_argument("--calendar", action="store_true", help="also grant Google Calendar event read/write (tools/gcal.py)"); s.set_defaults(f=cmd_auth)
    s = sub.add_parser("accounts"); s.set_defaults(f=cmd_accounts)
    s = sub.add_parser("search"); s.add_argument("account"); s.add_argument("query"); s.add_argument("-n", type=int, default=20); s.set_defaults(f=cmd_search)
    s = sub.add_parser("read"); s.add_argument("account"); s.add_argument("message_id"); s.set_defaults(f=cmd_read)
    s = sub.add_parser("attachments"); s.add_argument("account"); s.add_argument("message_id"); s.add_argument("out_dir"); s.set_defaults(f=cmd_attachments)
    a = ap.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()
