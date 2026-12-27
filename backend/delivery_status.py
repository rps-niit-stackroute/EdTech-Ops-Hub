"""What a program's schedule, attendance and SOW add up to: which sessions count for the
month, which still need attendance, and which an administrator has to look at first.

Pure functions only (no database), so the team member workspace, the administrator
overview and the monthly Excel all work from exactly the same rules."""
import os
import re
from datetime import date

# Reminders start here: attendance processed before this wasn't always linked to a
# program, so older sessions would all look as if they had been missed.
DEFAULT_REMINDERS_START = date(2027, 1, 1)
LATE_AFTER_DAYS = 2  # attendance this many days after the session is late

# A slot that was only being held: nothing was delivered, so nobody is reminded about it.
_RESERVE_RE = re.compile(
    r"\breserved?\b|\bplaceholder\b|\bholiday\b"
    r"|\b(?:buffer|temp|temporary|tentative|blocked)\s+(?:slot|session|day|date|class|hold)\b"
    r"|^\s*(?:buffer|temp|temporary|tentative|blocked)\s*\d*\s*$", re.I)
# Held with learners, but not a module, so not usually counted.
_ACTIVITY_RES = (
    (re.compile(r"\bkick[\s\-–]?off", re.I), "Kick-off"),
    (re.compile(r"\bintrospect", re.I), "Introspect"),
    (re.compile(r"\binfo(?:rmation)?\s+session\b", re.I), "Info session"),
    (re.compile(r"\binternal\s+session\b", re.I), "Internal session"),
    (re.compile(r"\borientation\b", re.I), "Orientation"),
    (re.compile(r"\bactivit(?:y|ies)\b", re.I), "Activity session"),
)
# What "Add session" in the program drawer fills in until someone types the real name.
_UNNAMED_KEYS = {"", "new session"}


def reminders_start():
    raw = os.environ.get("REMINDERS_START_DATE", "").strip()
    return _iso(raw) or DEFAULT_REMINDERS_START


def _iso(value):
    try:
        return date.fromisoformat(str(value)[:10]) if value else None
    except ValueError:
        return None


def module_key(name):
    """How two module names are compared: case, spacing and punctuation don't make a
    different module ("Module 1 - Intro" = "module 1: intro"), but C, C++ and C# do."""
    return " ".join(re.findall(r"[\w+#]+", str(name or "").casefold()))


def session_ref(date_iso, name):
    return f"{date_iso}|{module_key(name)}"


def is_unnamed(name):
    return module_key(name) in _UNNAMED_KEYS


def is_reserve(topic):
    return bool(_RESERVE_RE.search(topic or ""))


def activity_label(topic):
    """'Reserve slot', 'Kick-off', 'Introspect'... or None for an ordinary module."""
    if is_reserve(topic):
        return "Reserve slot"
    for rx, label in _ACTIVITY_RES:
        if rx.search(topic or ""):
            return label
    return None


# --------------------------- Sessions on the schedule ---------------------------
def occurrences(sessions):
    """One entry per program + date + module. Co-mentored sessions are stored once per
    mentor, and a module listed twice on one day is still one session, so both are
    merged here before anything is counted. Cancelled sessions are left out."""
    out = {}
    for s in sessions:
        if s.get("status") == "cancelled" or _iso(s.get("date")) is None:
            continue
        key = (s.get("program_id"), s["date"][:10], module_key(s.get("topic")))
        o = out.get(key)
        if o is None:
            o = out[key] = {
                "program_id": key[0], "date": key[1], "module": (s.get("topic") or "").strip(),
                "ref": f"{key[1]}|{key[2]}", "start_time": s.get("start_time") or "",
                "end_time": s.get("end_time") or "", "mentors": [], "session_ids": [],
                "extra": False, "record": None, "mark": None,
            }
        o["session_ids"].append(s.get("id"))
        mentor = (s.get("mentor_name") or "").strip()
        if mentor and mentor not in o["mentors"]:
            o["mentors"].append(mentor)
    return sorted(out.values(), key=lambda o: (o["date"], o["start_time"], o["module"]))


def _saved_at(r):
    return r.get("updated_at") or r.get("created_at") or ""


def latest_records(records):
    """The one attendance record that counts per program + date + module. Days processed
    twice before replacing existed left two behind; the later one wins."""
    out = {}
    for r in records:
        key = (r.get("program_id"), str(r.get("date"))[:10], module_key(r.get("session_name")))
        if key not in out or _saved_at(r) >= _saved_at(out[key]):
            out[key] = r
    return out


def link(occs, records, marks):
    """Attaches each session's attendance record and any decision made about it.
    Attendance saved for something that isn't on the schedule comes back as an entry of
    its own (extra=True), so it is looked at rather than lost.

    A record is matched on date + module. Older records were named by hand, so one whose
    name doesn't match is still taken as that day's session when there is exactly one
    session and one such record left on that date."""
    left = latest_records(records)
    for o in occs:
        o["record"] = left.pop((o["program_id"], o["date"], module_key(o["module"])), None)

    spare_occ, spare_rec = {}, {}
    for o in occs:
        if o["record"] is None:
            spare_occ.setdefault((o["program_id"], o["date"]), []).append(o)
    for key, r in left.items():
        if not r.get("extra"):
            spare_rec.setdefault(key[:2], []).append(key)
    for day, keys in spare_rec.items():
        if len(keys) == 1 and len(spare_occ.get(day, [])) == 1:
            spare_occ[day][0]["record"] = left.pop(keys[0])

    extras = [{
        "program_id": pid, "date": d, "module": (r.get("session_name") or "").strip(), "ref": f"{d}|{mk}",
        "start_time": "", "end_time": "", "mentors": [], "session_ids": [],
        "extra": True, "record": r, "mark": None,
    } for (pid, d, mk), r in left.items()]

    by_mark = {(m["program_id"], m["date"], m["module_key"]): m for m in marks}
    everything = occs + extras
    for o in everything:
        o["mark"] = by_mark.get((o["program_id"], o["date"], module_key(o["module"])))
    return sorted(everything, key=lambda o: (o["date"], o["start_time"], o["module"]))


# --------------------------- What each session counts as ---------------------------
def check_reasons(o):
    """Why an administrator has to look at this session before it counts ([] = it doesn't)."""
    reasons = []
    if o["extra"]:
        reasons.append("Not on the schedule")
    label = activity_label(o["module"])
    if label:
        reasons.append(label)
    if is_unnamed(o["module"]):
        reasons.append("No module name")
    if not o["mentors"] and not o["extra"] and not label:
        reasons.append("No mentor")
    not_needed = (o["mark"] or {}).get("not_needed")
    if not_needed and o["record"] is None:  # attendance taken after all settles it
        same = label and not_needed["reason"].strip().casefold() == label.casefold()  # said once already
        reasons.append("Attendance not needed" if same else f"Attendance not needed: {not_needed['reason']}")
    return reasons


def assess(o, today):
    """Adds to the session: reasons, bucket and state.

    bucket: 'completed' | 'pending' (both counted), 'checking' (an administrator decides)
    or 'not_counted' (they decided not to). Completed means the date has passed and
    attendance is recorded; someone saying it wasn't needed stands in for the record, but
    that alone sends the session to checking, so it can't be counted without an administrator.

    state is what the attendance itself looks like: 'recorded', 'not_needed', 'upcoming',
    'today' or 'missing'."""
    mark = o["mark"] or {}
    decision = mark.get("decision")
    d = _iso(o["date"])
    if o["record"] is not None:
        state = "recorded"
    elif mark.get("not_needed"):
        state = "not_needed"
    elif d > today:
        state = "upcoming"
    elif d == today:
        state = "today"
    else:
        state = "missing"

    reasons = check_reasons(o)
    if decision == "skip":
        bucket = "not_counted"
    elif reasons and decision != "count":
        bucket = "checking"
    elif d <= today and state in ("recorded", "not_needed"):
        bucket = "completed"
    else:
        bucket = "pending"
    return {**o, "reasons": reasons, "decision": decision, "state": state, "bucket": bucket}


def attendance_due(a, today, start=None):
    """Days since this assessed session, if its attendance is still owed; otherwise None.
    Due from the day after. Reserve slots and sessions an administrator ruled out never are."""
    d = _iso(a["date"])
    if a["state"] != "missing" or a["decision"] == "skip" or is_reserve(a["module"]):
        return None
    if start is not None and d < start:
        return None
    return (today - d).days


def in_month(o, month, year):
    d = _iso(o["date"])
    return d is not None and (d.month, d.year) == (month, year)


def month_counts(assessed):
    """The figures for one program's sessions in one month."""
    n = {"completed": 0, "pending": 0, "checking": 0, "not_counted": 0, "missing": 0, "upcoming": 0}
    for a in assessed:
        n[a["bucket"]] += 1
        if a["bucket"] == "pending":
            n["missing" if a["state"] == "missing" else "upcoming"] += 1
    n["total"] = n["completed"] + n["pending"]
    return n


# --------------------------- SOW ---------------------------
def month_is_over(month, year, today):
    return (year, month) < (today.year, today.month)


def months_since(start, today):
    """[(month, year)] from the start month up to this one."""
    out, m, y = [], start.month, start.year
    while (y, m) <= (today.year, today.month):
        out.append((m, y))
        m, y = (1, y + 1) if m == 12 else (m + 1, y)
    return out


def sow_state(rows, snapshots, month_over):
    """Where one program's SOW stands for one month.
    rows: {mentor: (sessions, hours)} as the SOW would bill them now.
    snapshots: {mentor: the row saved when a SOW was last downloaded}.

    'none' (nothing to bill), 'not_due' (month still running), 'not_done', 'partial' (some
    mentors never downloaded), 'changed' (the schedule moved since the download) or 'done'."""
    snaps = {m: s for m, s in snapshots.items() if s.get("sessions_conducted")}
    if not rows and not snaps:
        return "none"
    if not snaps:
        return "not_done" if month_over else "not_due"
    for mentor, s in snaps.items():
        now = rows.get(mentor)
        if now is None or now[0] != s["sessions_conducted"] or abs(now[1] - s["total_hours"]) > 0.01:
            return "changed"
    return "partial" if set(rows) - set(snaps) else "done"
