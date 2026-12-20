#!/usr/bin/env python3
"""Google Calendar access for George. Uses the same tokens as tools/gmail.py;
the account must have been authorized with `tools/gmail.py auth <account> --calendar`.

  .venv/bin/python tools/gcal.py list <account> [--start YYYY-MM-DD] [--end YYYY-MM-DD] [--tag TAG]
  .venv/bin/python tools/gcal.py push <account> <events.json> --tag TAG [--dry-run]
      Creates the events in the JSON file on the primary calendar, skipping ones already there.
      Each event: {"date": "YYYY-MM-DD", "summary", "desc", "location",
                   "time": null (all-day) or ["HHMMSS", "HHMMSS"]}.
      Events are marked with a private property george_tag=TAG and a per-event key, so pushes are
      idempotent and a whole batch can be removed with `delete`.
  .venv/bin/python tools/gcal.py delete <account> --tag TAG [--from YYYY-MM-DD] [--dry-run]
      Deletes only events George created with that tag (optionally only those on/after --from).
"""
import argparse
import datetime as dt
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gmail import service  # noqa: E402

TZ = "America/Los_Angeles"


def cal(account):
    return service(account, "calendar", "v3")


def tagged(svc, tag, start=None):
    out, tok = [], None
    while True:
        kw = dict(calendarId="primary", privateExtendedProperty=f"george_tag={tag}", maxResults=2500,
                  singleEvents=True, pageToken=tok)
        if start:
            kw["timeMin"] = f"{start}T00:00:00Z"
        r = svc.events().list(**kw).execute()
        out += r.get("items", [])
        tok = r.get("nextPageToken")
        if not tok:
            return out


def key(e):
    return hashlib.sha1(f"{e['date']}|{e['summary']}".encode()).hexdigest()[:16]


def body(e, tag):
    d = dt.date.fromisoformat(e["date"])
    b = {"summary": e["summary"], "description": e.get("desc", ""),
         "extendedProperties": {"private": {"george_tag": tag, "george_key": key(e)}}}
    if e.get("location"):
        b["location"] = e["location"]
    t = e.get("time")
    if t:
        f = lambda s: f"{d}T{s[:2]}:{s[2:4]}:{s[4:6]}"
        b["start"] = {"dateTime": f(t[0]), "timeZone": e.get("tz", TZ)}
        b["end"] = {"dateTime": f(t[1]), "timeZone": e.get("tz", TZ)}
        b["reminders"] = {"useDefault": True}
    else:
        b["start"] = {"date": str(d)}
        b["end"] = {"date": str(d + dt.timedelta(days=1))}
        b["transparency"] = "transparent"
        b["reminders"] = {"useDefault": False}
    return b


def cmd_push(a):
    svc = cal(a.account)
    events = json.load(open(a.file))
    have = {ev.get("extendedProperties", {}).get("private", {}).get("george_key") for ev in tagged(svc, a.tag)}
    new = [e for e in events if key(e) not in have]
    print(f"{len(events)} events in file, {len(events) - len(new)} already on calendar, {len(new)} to create")
    if a.dry_run:
        return
    for i, e in enumerate(new, 1):
        svc.events().insert(calendarId="primary", body=body(e, a.tag)).execute()
        if i % 20 == 0:
            print(f"  created {i}/{len(new)}")
    print("done")


def cmd_delete(a):
    svc = cal(a.account)
    evs = tagged(svc, a.tag, a.start)
    print(f"{len(evs)} events tagged {a.tag}" + (f" from {a.start}" if a.start else ""))
    if a.dry_run:
        return
    for ev in evs:
        svc.events().delete(calendarId="primary", eventId=ev["id"]).execute()
    print("deleted")


def cmd_list(a):
    svc = cal(a.account)
    if a.tag:
        evs = tagged(svc, a.tag, a.start)
    else:
        start = a.start or str(dt.date.today())
        end = a.end or str(dt.date.fromisoformat(start) + dt.timedelta(days=7))
        evs = svc.events().list(calendarId="primary", timeMin=f"{start}T00:00:00Z", timeMax=f"{end}T00:00:00Z",
                                singleEvents=True, orderBy="startTime", maxResults=2500).execute().get("items", [])
    for ev in evs:
        s = ev["start"].get("dateTime") or ev["start"].get("date")
        print(json.dumps({"id": ev["id"], "start": s, "summary": ev.get("summary"), "location": ev.get("location")},
                         ensure_ascii=False))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("list"); s.add_argument("account"); s.add_argument("--start"); s.add_argument("--end"); s.add_argument("--tag"); s.set_defaults(f=cmd_list)
    s = sub.add_parser("push"); s.add_argument("account"); s.add_argument("file"); s.add_argument("--tag", required=True); s.add_argument("--dry-run", action="store_true"); s.set_defaults(f=cmd_push)
    s = sub.add_parser("delete"); s.add_argument("account"); s.add_argument("--tag", required=True); s.add_argument("--from", dest="start"); s.add_argument("--dry-run", action="store_true"); s.set_defaults(f=cmd_delete)
    a = ap.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()
