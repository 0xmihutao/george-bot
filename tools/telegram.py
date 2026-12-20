#!/usr/bin/env python3
"""Telegram channel between George and the user (Bot API, stdlib only).

Config: secrets/telegram.json -> {"token": "...", "chat_id": 123}
  setup               find the user's chat_id (message the bot first) and save it
  send "<text>"       send a message to the user
  inbox               print new messages from the user since last check (JSON lines)
  wait [seconds]      block up to N seconds (default 600) for the user's next reply, then print it

Only messages from the configured chat_id are ever returned; anything else is ignored.
"""
import json
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CFG = ROOT / "secrets" / "telegram.json"
STATE = ROOT / "secrets" / "telegram_state.json"


def load(p, default):
    return json.loads(p.read_text()) if p.exists() else default


def save(p, data):
    p.write_text(json.dumps(data, indent=2))
    p.chmod(0o600)


def api(token, method, http_timeout=30, **params):
    url = f"https://api.telegram.org/bot{token}/{method}"
    data = urllib.parse.urlencode({k: json.dumps(v) if isinstance(v, (list, dict)) else v
                                   for k, v in params.items()}).encode()
    with urllib.request.urlopen(url, data=data, timeout=http_timeout) as r:
        res = json.load(r)
    if not res.get("ok"):
        sys.exit(f"Telegram error: {res}")
    return res["result"]


def cfg():
    c = load(CFG, {})
    if not c.get("token"):
        sys.exit(f"No bot token. Put {{\"token\": \"...\"}} in {CFG}")
    return c


def updates(c, timeout=0):
    st = load(STATE, {"offset": 0})
    res = api(c["token"], "getUpdates", timeout + 10, offset=st["offset"], timeout=timeout)
    out = []
    for u in res:
        st["offset"] = u["update_id"] + 1
        m = u.get("message") or u.get("edited_message")
        if m and m["chat"]["id"] == c.get("chat_id") and m.get("text"):
            out.append({"date": m["date"], "text": m["text"]})
    save(STATE, st)
    return out


def main():
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help"):
        sys.exit(__doc__)
    cmd, args = sys.argv[1], sys.argv[2:]
    c = cfg()
    if cmd == "setup":
        me = api(c["token"], "getMe")
        chats = {u["message"]["chat"]["id"]: u["message"]["chat"]
                 for u in api(c["token"], "getUpdates") if "message" in u}
        private = [ch for ch in chats.values() if ch["type"] == "private"]
        if len(private) != 1:
            sys.exit(f"Found {len(private)} private chats with @{me['username']}. "
                     f"Have the user (only) send the bot a message, then re-run setup.")
        c["chat_id"] = private[0]["id"]
        save(CFG, c)
        updates(c)  # mark existing messages as read
        print(f"Bot @{me['username']} linked to chat {c['chat_id']} "
              f"({private[0].get('first_name', '')} @{private[0].get('username', '')})")
    elif cmd == "send":
        if not c.get("chat_id"):
            sys.exit("Run setup first.")
        api(c["token"], "sendMessage", chat_id=c["chat_id"], text=" ".join(args))
        print("sent")
    elif cmd == "inbox":
        for m in updates(c):
            print(json.dumps(m, ensure_ascii=False))
    elif cmd == "wait":
        secs = int(args[0]) if args else 600
        remaining = secs
        while remaining > 0:
            chunk = min(50, remaining)
            msgs = updates(c, timeout=chunk)
            if msgs:
                for m in msgs:
                    print(json.dumps(m, ensure_ascii=False))
                return
            remaining -= chunk
        print("(no reply)")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
