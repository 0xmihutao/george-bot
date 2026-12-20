#!/usr/bin/env python3
"""Where is the user, what's next on their calendar, and do they need to leave now?

  .venv/bin/python tools/next_move.py [--hours 6] [--account personal]

Reads their latest Telegram location (~/.claude/channels/telegram/location/latest.json) and the
upcoming timed calendar events that have a location. It matches each location against
life_ops/places/known_places.json and estimates travel time by walking, Muni and Lyft from the
Google Routes API (real walk/transit/drive times; key in secrets/google_maps.json),
falling back to straight-line distance (x1.3 for the street grid) if Google is unavailable. Places marked home_before (Costco: they grab their
wagon) are routed via Home first. The first event is measured from their current
location and each later one from the previous event's place. After a carry_home place (Costco) it
routes via Home, adding the walk and unload time, and checks each gap is long enough. Prints JSON lines with a leave-by time per mode.
Everything is computed locally; no coordinates are sent anywhere. For unknown places it prints
"unknown_place" (add them to known_places.json, or estimate by hand).
"""
import argparse, datetime as dt, json, math, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from gmail import service  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
LOC = Path.home() / ".claude/channels/telegram/location/latest.json"
PLACES = ROOT / "life_ops/places/known_places.json"
# effective door-to-door speeds (mph) and fixed overhead (min): waiting, parking, finding the room
MODES = {"walk": (3.0, 2), "muni": (7.0, 10), "lyft": (11.0, 8)}
BUFFER_MIN = 5


MAPS_KEY_FILE = ROOT / "secrets/google_maps.json"
GMODE = {"walk": "WALK", "muni": "TRANSIT", "lyft": "DRIVE"}


# --- Route cache: the check-work loop runs every 2 min, so cache Google Routes answers to avoid
# thousands of billable API calls a day. Key = origin/dest rounded to ~100 m + mode + 15-min time
# bucket (walking ignores time). Stored outside the repo (contains coordinates).
_CACHE_FILE = Path.home() / ".cache/george_routes.json"
_CACHE_TTL = {"walk": 7 * 86400, "muni": 6 * 3600, "lyft": 3 * 3600, "route": 6 * 3600}
try:
    _CACHE = json.loads(_CACHE_FILE.read_text())
except Exception:
    _CACHE = {}

def _ckey(kind, a, b, t):
    r = lambda x: f"{x[0]:.3f},{x[1]:.3f}"
    if kind == "walk" or t is None:
        tb = "any" if kind == "walk" else "now" + str(int(dt.datetime.now().timestamp() // 900))
    else:
        tb = str(int(t.timestamp() // 900))
    return f"{kind}|{r(a)}|{r(b)}|{tb}"

def _cget(key, kind):
    import time
    v = _CACHE.get(key)
    if v and time.time() - v[0] < _CACHE_TTL.get(kind, 3600):
        return v[1], True
    return None, False

def _cput(key, val):
    import time
    if val is None:
        return
    _CACHE[key] = [time.time(), val]
    try:
        _CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        now = time.time()
        for k in [k for k, v in _CACHE.items() if now - v[0] > 7 * 86400]:
            _CACHE.pop(k, None)
        _CACHE_FILE.write_text(json.dumps(_CACHE))
    except Exception:
        pass


def google_minutes(a, b, mode, arrive_by=None):
    """Real travel time in minutes from the Google Routes API, or None if unavailable.
    Timed for the trip that ARRIVES by `arrive_by`: transit uses arrivalTime (real schedule);
    driving re-queries with departureTime = arrive_by - first estimate (predicted traffic then).
    Walking doesn't depend on time."""
    if mode == "lyft" and arrive_by is not None:
        first = _google(a, b, mode, None)
        if first is None:
            return None
        depart = arrive_by - dt.timedelta(minutes=first + 6)
        if depart > dt.datetime.now(dt.timezone.utc):
            again = _google(a, b, mode, None, depart=depart)
            return again if again is not None else first
        return first
    return _google(a, b, mode, arrive_by)


def _google(a, b, mode, arrive_by, depart=None):
    key = _ckey(mode, a, b, depart or arrive_by)
    val, hit = _cget(key, mode)
    if hit:
        return val
    val = _google_raw(a, b, mode, arrive_by, depart)
    _cput(key, val)
    return val


def _google_raw(a, b, mode, arrive_by, depart=None):
    import urllib.request
    if not MAPS_KEY_FILE.exists():
        return None
    key = json.loads(MAPS_KEY_FILE.read_text())["api_key"]
    body = {"origin": {"location": {"latLng": {"latitude": a[0], "longitude": a[1]}}},
            "destination": {"location": {"latLng": {"latitude": b[0], "longitude": b[1]}}},
            "travelMode": GMODE[mode]}
    if mode == "lyft":
        body["routingPreference"] = "TRAFFIC_AWARE"
    fmt = lambda t: t.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if mode == "muni" and arrive_by is not None:
        body["arrivalTime"] = fmt(arrive_by)
    if depart is not None:
        body["departureTime"] = fmt(depart)
    req = urllib.request.Request("https://routes.googleapis.com/directions/v2:computeRoutes",
                                 data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "X-Goog-Api-Key": key,
                                          "X-Goog-FieldMask": "routes.duration,routes.distanceMeters"})
    try:
        r = json.loads(urllib.request.urlopen(req, timeout=10).read())
        return int(r["routes"][0]["duration"].rstrip("s")) / 60
    except Exception:
        return None


def transit_route(a, b, arrive_by=None):
    key = _ckey("route", a, b, arrive_by)
    val, hit = _cget(key, "route")
    if hit:
        return val
    val = _transit_route_raw(a, b, arrive_by)
    _cput(key, val)
    return val


def _transit_route_raw(a, b, arrive_by=None):
    """Step-by-step Muni route from the Google Routes API, e.g.
    "walk 4 min → 38R Geary: Geary & Stockton → Geary & Fillmore (6 stops) → walk 2 min". None if unavailable."""
    import urllib.request
    if not MAPS_KEY_FILE.exists():
        return None
    key = json.loads(MAPS_KEY_FILE.read_text())["api_key"]
    body = {"origin": {"location": {"latLng": {"latitude": a[0], "longitude": a[1]}}},
            "destination": {"location": {"latLng": {"latitude": b[0], "longitude": b[1]}}},
            "travelMode": "TRANSIT"}
    if arrive_by is not None:
        body["arrivalTime"] = arrive_by.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    req = urllib.request.Request("https://routes.googleapis.com/directions/v2:computeRoutes",
                                 data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "X-Goog-Api-Key": key,
                                          "X-Goog-FieldMask": "routes.legs.steps.travelMode,routes.legs.steps.staticDuration,routes.legs.steps.transitDetails"})
    try:
        r = json.loads(urllib.request.urlopen(req, timeout=10).read())
        steps = r["routes"][0]["legs"][0]["steps"]
    except Exception:
        return None
    parts, walk = [], 0.0
    for st in steps:
        if st.get("travelMode") == "TRANSIT" and st.get("transitDetails"):
            if walk >= 1:
                parts.append(f"walk {round(walk)} min")
            walk = 0.0
            td = st["transitDetails"]
            line = td.get("transitLine", {})
            name = line.get("nameShort") or line.get("name") or "transit"
            if line.get("nameShort") and line.get("name") and line["name"] != line["nameShort"]:
                name = f"{line['nameShort']} {line['name']}"
            sd = td.get("stopDetails", {})
            dep = sd.get("departureStop", {}).get("name", "?")
            arr = sd.get("arrivalStop", {}).get("name", "?")
            when = ""
            dt_s = sd.get("departureTime")
            if dt_s:
                try:
                    when = " at " + dt.datetime.fromisoformat(dt_s.replace("Z", "+00:00")).astimezone().strftime("%-I:%M%p").lower()
                except Exception:
                    pass
            parts.append(f"{name}{when} from {dep} → off at {arr} ({td.get('stopCount', '?')} stops, toward {td.get('headsign', '?')})")
        else:
            walk += int(str(st.get("staticDuration", "0s")).rstrip("s") or 0) / 60
    if walk >= 1:
        parts.append(f"walk {round(walk)} min")
    return " → ".join(parts) if parts else None


def km(a, b):
    R = 6371.0
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    dp, dl = p2 - p1, math.radians(b[1] - a[1])
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(math.sqrt(h))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--hours", type=float, default=6)
    ap.add_argument("--account", default=os.environ.get("GEORGE_ACCOUNT", "personal"))
    a = ap.parse_args()
    now = dt.datetime.now(dt.timezone.utc)
    if not LOC.exists():
        sys.exit("No location yet (ask the user to share live location in Telegram).")
    loc = json.loads(LOC.read_text())
    loc_ts = dt.datetime.fromisoformat(loc["ts"].replace("Z", "+00:00"))
    age_min = (now - loc_ts).total_seconds() / 60
    places = {k.lower(): v for k, v in json.loads(PLACES.read_text()).items() if not k.startswith("_")}
    here = (loc["lat"], loc["lon"])
    at = next((v["name"] for v in places.values() if km(here, (v["lat"], v["lon"])) < 0.15), None)
    print(json.dumps({"now": now.isoformat(), "location": here, "location_age_min": round(age_min),
                      "stale": age_min > 30, "at_known_place": at}))
    svc = service(a.account, "calendar", "v3")
    evs = svc.events().list(calendarId="primary", timeMin=now.isoformat(), singleEvents=True, orderBy="startTime",
                            timeMax=(now + dt.timedelta(hours=a.hours)).isoformat(), maxResults=50).execute().get("items", [])
    origin, origin_name, first = here, "current location", True
    prev_end, extra_after = None, 0
    for ev in evs:
        start = ev["start"].get("dateTime")
        if not start or not ev.get("location"):
            continue
        st = dt.datetime.fromisoformat(start)
        mins_until = (st - now).total_seconds() / 60
        if mins_until < 0:
            continue
        locs = ev["location"].lower()
        dest = next((v for k, v in places.items() if k in locs), None)
        out = {"event": ev.get("summary"), "start": start, "minutes_until": round(mins_until), "location": ev["location"]}
        if not dest:
            out["unknown_place"] = True
        else:
            at_home = km(origin, next(((v["lat"], v["lon"]) for v in places.values() if v["name"] == "Home"))) < 0.15
            if dest.get("home_before") and not at_home and origin_name != "Home (after dropping off groceries)":
                # e.g. Costco: they go home first to grab their wagon, so route via Home (+5 min)
                home = next(v for v in places.values() if v["name"] == "Home")
                first_leg_from = origin
                to_home = km(origin, (home["lat"], home["lon"])) * 0.621371 * 1.3
                out["via_home_first_mi"] = round(to_home, 2)
                origin, origin_name = (home["lat"], home["lon"]), "Home first, via " + origin_name
                # the leg to Home is the binding one; fold it into the distance below
                pre_leg = to_home
            else:
                pre_leg = 0
                first_leg_from = None
            d_mi = pre_leg + km(origin, (dest["lat"], dest["lon"])) * 0.621371 * 1.3
            out["dest"] = dest["name"]; out["from"] = origin_name; out["distance_mi"] = round(d_mi, 2)
            if d_mi < 0.1:
                out["already_there"] = True
            else:
                modes = {}
                for m, (mph, over) in MODES.items():
                    g = google_minutes(origin, (dest["lat"], dest["lon"]), m, st)
                    if g is None and first_leg_from is not None:
                        g = None
                    elif first_leg_from is not None:
                        g1 = google_minutes(first_leg_from, origin, m, st - dt.timedelta(minutes=g + 5))
                        g = None if g1 is None else g1 + dest.get('home_prep_min', 5) + g  # + time at home (wagon / change)
                    if g is not None:
                        # Google time + small overhead (Lyft pickup wait; walking to/from stops is included for transit)
                        t = g + {"walk": 0, "muni": 5, "lyft": 6}[m]  # Muni: buses can come up to 5 min early
                        src = "google"
                    else:
                        t = d_mi / mph * 60 + over + (dest.get('home_prep_min', 5) if first_leg_from is not None else 0)
                        src = "estimate"
                    leave = st - dt.timedelta(minutes=t + BUFFER_MIN)
                    modes[m] = {"travel_min": round(t), "source": src, "leave_by": leave.astimezone().strftime("%H:%M"),
                                "leave_in_min": round((leave - now).total_seconds() / 60)}
                if "muni" in modes and first_leg_from is None:
                    modes["muni"]["route"] = transit_route(origin, (dest["lat"], dest["lon"]), st)
                # Preference: walk if under 20 min, else Muni, Lyft only as a last resort
                w = modes.get("walk", {}).get("travel_min", 999)
                out["recommended"] = "walk" if w < 20 else ("muni" if "muni" in modes else "lyft")
                out["modes"] = modes
                if prev_end is not None:
                    gap = (st - prev_end).total_seconds() / 60 - extra_after
                    best = min(v["travel_min"] for v in modes.values())
                    out["gap_after_previous_min"] = round(gap)
                    out["feasible_from_previous"] = gap >= best + BUFFER_MIN
                if first:  # only the next appointment is measured from where they are now
                    out["leave_now"] = min(v["leave_in_min"] for v in modes.values()) <= 15
            origin, origin_name = (dest["lat"], dest["lon"]), dest["name"]
            if dest.get("carry_home"):  # e.g. Costco: walk home and put groceries away before the next stop
                home = next(v for v in places.values() if v["name"] == "Home")
                walk_home = km(origin, (home["lat"], home["lon"])) * 0.621371 * 1.3 / MODES["walk"][0] * 60
                out["then_home_min"] = round(walk_home + home.get("unload_min", 10))
                origin, origin_name = (home["lat"], home["lon"]), "Home (after dropping off groceries)"
                extra_after = out["then_home_min"]
        first = False
        if dest and not dest.get("carry_home"):
            extra_after = 0
        en = ev["end"].get("dateTime")
        prev_end = dt.datetime.fromisoformat(en) if en else None
        print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
