"""Nuveda LMS attendance report -> per-session participant lists.

A Nuveda report is one workbook for a whole delivery: a "Consolidated Attendance
Sheet" tab plus one tab per session. Each session tab has a small key/value block
(Course Title, Session Title, Facilitator Name, Session Date & Time, Actual Session
Date & Time, ...) and then a participant table where a person's first row carries
their name/email/status and every extra row below it is another join/leave pair:

    Participant | Email Address | ... | Attendance Status | ... | Joining Time | Leaving Time | ...
    Arya Kumari | arya@x.com    |     | Yes               |     | 10:32:54     | 11:56:47     |
                |               |     |                   |     | 12:06:15     | 12:40:18     |

Nuveda's own "Yes/No" is just "logged in at all" (someone in for ten minutes is a
Yes), and the report carries no attentiveness. So this module ignores that status
and turns each session into the same shape attendance_processor.parse_teams_export
returns, letting the existing tracker writer apply the program's own threshold and
attentiveness rule. Every report repeats all earlier sessions, so callers decide
which dates are new (see existing_tracker_dates in attendance_processor).

Time actually spent = the union of a person's join/leave segments (two devices or
a re-join that overlaps an earlier segment are not double-counted), clipped to the
session's actual start/end, so joining early or staying on after the close doesn't
inflate anyone's attendance."""
import io
import re
import zipfile
from datetime import datetime, date, time, timedelta

import openpyxl
from openpyxl.utils import column_index_from_string, get_column_letter

from excel_utils import normalize_teams_name


class NuvedaFormatError(ValueError):
    """The upload isn't a Nuveda attendance report this parser understands."""


# ----------------------------- workbook loading -----------------------------
_MERGE_RE = re.compile(r'<mergeCell ref="([^"]*)"\s*/>')
_CELL_RE = re.compile(r"^\$?([A-Z]{1,3})\$?(\d+)$")


def _fix_merge(match):
    """Nuveda writes some merged ranges back to front ("F11:E14"), which openpyxl
    refuses to open. Re-order each corner; drop a range that can't be read at all."""
    ref = match.group(1)
    parts = ref.split(":")
    if len(parts) != 2:
        return ""
    a, b = (_CELL_RE.match(p.strip().upper()) for p in parts)
    if not (a and b):
        return ""
    c1, c2 = sorted((column_index_from_string(a.group(1)), column_index_from_string(b.group(1))))
    r1, r2 = sorted((int(a.group(2)), int(b.group(2))))
    return f'<mergeCell ref="{get_column_letter(c1)}{r1}:{get_column_letter(c2)}{r2}"/>'


def _sanitized_xlsx(file_bytes):
    zin = zipfile.ZipFile(io.BytesIO(file_bytes))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename.startswith("xl/worksheets/") and item.filename.endswith(".xml"):
                data = _MERGE_RE.sub(_fix_merge, data.decode("utf-8")).encode("utf-8")
            zout.writestr(item, data)
    return out.getvalue()


def load_report(file_bytes):
    """Open a Nuveda export (values only), repairing its reversed merged ranges."""
    try:
        return openpyxl.load_workbook(io.BytesIO(_sanitized_xlsx(file_bytes)), data_only=True)
    except zipfile.BadZipFile as e:
        raise NuvedaFormatError("This isn't an .xlsx file. Upload the Nuveda attendance report as downloaded.") from e
    except Exception as e:  # malformed beyond the known merge quirk
        raise NuvedaFormatError(f"Couldn't open the Nuveda report: {e}") from e


# ----------------------------- small parsers -----------------------------
def _txt(v):
    return "" if v is None else str(v).strip()


_TIME_FORMATS = ("%H:%M:%S", "%H:%M", "%I:%M:%S %p", "%I:%M %p", "%I:%M:%S%p", "%I:%M%p")


def _parse_clock(v):
    """A join/leave cell -> datetime.time, or None. Accepts real times, datetimes,
    Excel day fractions and the "10:32:54" / "10:32 AM" strings Nuveda writes."""
    if v is None or v == "":
        return None
    if isinstance(v, datetime):
        return v.time().replace(microsecond=0)
    if isinstance(v, time):
        return v.replace(microsecond=0)
    if isinstance(v, (int, float)) and 0 <= v < 1:
        secs = round(v * 86400)
        return time(secs // 3600 % 24, secs // 60 % 60, secs % 60)
    s = re.sub(r"\s+", " ", str(v).strip().upper())
    for fmt in _TIME_FORMATS:
        try:
            return datetime.strptime(s, fmt).time()
        except ValueError:
            continue
    return None


_WINDOW_RE = re.compile(
    r"(\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4})\s+(\d{1,2}:\d{2}\s*[AP]M)\s*[-–to ]+\s*(\d{1,2}:\d{2}\s*[AP]M)", re.I)
_TAB_RE = re.compile(r"(\d{1,2}\s+[A-Za-z]{3}\s+\d{4})\s+(\d{1,2})\s(\d{2})\s*-\s*(\d{1,2})\s(\d{2})")


def _parse_day(s):
    for fmt in ("%d %b %Y", "%d %B %Y"):
        try:
            return datetime.strptime(s.strip(), fmt).date()
        except ValueError:
            continue
    return None


def _clock12(s):
    return datetime.strptime(re.sub(r"\s+", "", s.upper()), "%I:%M%p").time()


def parse_session_window(text):
    """'23 Nov 2026 10:30 AM-01:00 PM' -> (date, start time, end time), or None."""
    m = _WINDOW_RE.search(_txt(text))
    if not m:
        return None
    d = _parse_day(m.group(1))
    if not d:
        return None
    try:
        return d, _clock12(m.group(2)), _clock12(m.group(3))
    except ValueError:
        return None


def _window_from_tab_name(title):
    """Tab names look like '23 Nov 2026 10 30-01 00' (12-hour clock, no AM/PM).
    Used only when the key/value block has no readable date/time."""
    m = _TAB_RE.search(title or "")
    if not m:
        return None
    d = _parse_day(m.group(1))
    if not d:
        return None
    sh, sm, eh, em = (int(x) for x in m.group(2, 3, 4, 5))
    # an end hour below the start hour is a PM time on a 12-hour clock (10:30 -> 01:00)
    if eh < sh or (eh == sh and em < sm):
        eh += 12
    if sh > 23 or eh > 23:
        return None
    return d, time(sh, sm), time(eh, em)


# ----------------------------- one session tab -----------------------------
_META_KEYS = {
    "course title": "course_title",
    "session title": "session_title",
    "facilitator name": "facilitator",
    "session date & time": "planned_window",
    "actual session date & time": "actual_window",
    "session type": "session_type",
}


def _read_meta(ws, header_row):
    meta = {}
    for r in range(1, header_row):
        key = _txt(ws.cell(r, 1).value).lower().rstrip(":")
        if key in _META_KEYS:
            # the value sits in the first non-empty cell to the right of the label
            for c in range(2, min(ws.max_column, 8) + 1):
                v = _txt(ws.cell(r, c).value)
                if v:
                    meta[_META_KEYS[key]] = v
                    break
    return meta


def _find_table(ws):
    """(header_row, {field: column}) for the participant table, or (None, {})."""
    for r in range(1, min(ws.max_row, 30) + 1):
        cols = {}
        for c in range(1, ws.max_column + 1):
            h = _txt(ws.cell(r, c).value).lower()
            if not h:
                continue
            if h in ("participant", "participant name", "name") and "name" not in cols:
                cols["name"] = c
            elif "email" in h:
                cols["email"] = c
            elif h.startswith("attendance status"):
                cols["status"] = c
            elif h.startswith("joining time") or h == "join time":
                cols["join"] = c
            elif h.startswith("leaving time") or h == "leave time":
                cols["leave"] = c
        if {"name", "join", "leave"} <= cols.keys():
            return r, cols
    return None, {}


def is_session_sheet(ws):
    return _find_table(ws)[0] is not None


def _union_minutes(segments, lo=None, hi=None):
    """Total minutes covered by (start, end) datetime pairs, overlaps counted once,
    optionally clipped to [lo, hi]."""
    clipped = []
    for a, b in segments:
        if lo is not None:
            a = max(a, lo)
        if hi is not None:
            b = min(b, hi)
        if b > a:
            clipped.append((a, b))
    clipped.sort()
    total = timedelta()
    cur_a = cur_b = None
    for a, b in clipped:
        if cur_b is None or a > cur_b:
            if cur_b is not None:
                total += cur_b - cur_a
            cur_a, cur_b = a, b
        else:
            cur_b = max(cur_b, b)
    if cur_b is not None:
        total += cur_b - cur_a
    return total.total_seconds() / 60.0


def _teams_style_stamp(dt):
    """Same text shape the Login sheet already holds from Teams ('3/18/26, 9:56:34 AM')."""
    return f"{dt.month}/{dt.day}/{dt.strftime('%y')}, {dt.strftime('%I:%M:%S %p').lstrip('0')}"


def _collect_people(ws, header_row, cols):
    people, cur = [], None
    for r in range(header_row + 1, ws.max_row + 1):
        name = _txt(ws.cell(r, cols["name"]).value)
        join = _parse_clock(ws.cell(r, cols["join"]).value)
        leave = _parse_clock(ws.cell(r, cols["leave"]).value)
        if name:
            if name.lower() in ("participant", "participant name", "name"):
                cur = None  # a repeated header row
                continue
            cur = {
                "raw": name,
                "email": _txt(ws.cell(r, cols["email"]).value) if "email" in cols else "",
                "status": _txt(ws.cell(r, cols["status"]).value) if "status" in cols else "",
                "times": [],
            }
            people.append(cur)
        if cur is not None and join is not None:
            cur["times"].append((join, leave))
    return people


def _segments_for(person, day):
    """Join/leave clock pairs -> datetime segments on the session day. A leave
    earlier than its join crossed midnight; a join with no leave is dropped (no
    way to know how long they stayed) but still counts as a login."""
    segs = []
    for j, l in person["times"]:
        if l is None:
            continue
        a, b = datetime.combine(day, j), datetime.combine(day, l)
        if b < a:
            b += timedelta(days=1)
        segs.append((a, b))
    return segs


def parse_session_sheet(ws):
    """One session tab -> dict, or None if this tab has no participant table.
    {session_date (ISO), session_title, course_title, facilitator, start, end
    ('HH:MM'), session_minutes, max_minutes, participants:[{raw, name, email,
    minutes, away_minutes, first_join, last_leave, logins, nuveda_status,
    raw_minutes}],
    excluded:[names left out as the facilitator], marked_no_login:[names Nuveda
    says attended but with no login time], sheet}"""
    header_row, cols = _find_table(ws)
    if header_row is None:
        return None
    meta = _read_meta(ws, header_row)
    window = (parse_session_window(meta.get("actual_window"))
              or parse_session_window(meta.get("planned_window"))
              or _window_from_tab_name(ws.title))
    if not window:
        raise NuvedaFormatError(f"Tab '{ws.title}' has no readable session date and time.")
    day, start_t, end_t = window
    lo = datetime.combine(day, start_t)
    hi = datetime.combine(day, end_t)
    if hi <= lo:
        hi += timedelta(days=1)
    session_minutes = (hi - lo).total_seconds() / 60.0

    facilitator = _norm_name(meta.get("facilitator", ""))
    participants, excluded, marked_no_login = [], [], []
    for p in _collect_people(ws, header_row, cols):
        if not p["times"]:
            # Never logged in: absent (Teams exports don't list absentees either).
            # Nuveda sometimes still says "Yes" here, i.e. marked present by hand
            # with no login behind it; surface those for a human to confirm.
            if p["status"].lower() == "yes" and not (facilitator and _norm_name(p["raw"]) == facilitator):
                marked_no_login.append(p["raw"])
            continue
        if facilitator and _norm_name(p["raw"]) == facilitator:
            excluded.append(p["raw"])
            continue
        segs = _segments_for(p, day)
        first = min((datetime.combine(day, j) for j, _ in p["times"]), default=None)
        last = max((b for _, b in segs), default=None)
        minutes = _union_minutes(segs, lo, hi)
        # Time away mid-session: between their first join and last leave (inside the
        # session window), the minutes they weren't connected. A platform-wide
        # reconnect costs seconds; someone who stepped out for half an hour shows here.
        span = 0.0
        if first and last:
            span = max(0.0, (min(last, hi) - max(first, lo)).total_seconds() / 60.0)
        participants.append({
            "raw": p["raw"],
            "name": normalize_teams_name(p["raw"]),
            "email": p["email"],
            "minutes": round(minutes, 2),
            "away_minutes": round(max(0.0, span - minutes), 1),
            "raw_minutes": round(_union_minutes(segs), 2),
            "first_join": _teams_style_stamp(first) if first else "",
            "last_leave": _teams_style_stamp(last) if last else "",
            "logins": len(p["times"]),
            "nuveda_status": p["status"],
        })

    return {
        "sheet": ws.title,
        "session_date": day.isoformat(),
        "session_title": meta.get("session_title") or meta.get("course_title") or ws.title,
        "course_title": meta.get("course_title", ""),
        "facilitator": meta.get("facilitator", ""),
        "start": start_t.strftime("%H:%M"),
        "end": end_t.strftime("%H:%M"),
        "session_minutes": session_minutes,
        "max_minutes": max((p["minutes"] for p in participants), default=0.0),
        "participants": participants,
        "excluded": excluded,
        "marked_no_login": marked_no_login,
    }


def _norm_name(s):
    return re.sub(r"\s+", " ", re.sub(r"[,.]", " ", _txt(s).lower())).strip()


# ----------------------------- whole report -----------------------------
def parse_nuveda_report(file_bytes):
    """All session tabs in date order -> {delivery_title, sessions:[...]}.
    Raises NuvedaFormatError when no tab looks like a Nuveda session."""
    wb = load_report(file_bytes)
    sessions = []
    for ws in wb.worksheets:
        parsed = parse_session_sheet(ws)
        if parsed is not None:
            sessions.append(parsed)
    if not sessions:
        raise NuvedaFormatError(
            "No session tabs found. A Nuveda attendance report has one tab per session with "
            "'Participant', 'Joining Time' and 'Leaving Time' columns.")
    # Two tabs for the same date (e.g. a morning and an afternoon slot) stay separate
    # sessions; order by date then start time so the tracker reads left to right.
    sessions.sort(key=lambda s: (s["session_date"], s["start"]))
    return {"delivery_title": _delivery_title(wb), "sessions": sessions}


def _delivery_title(wb):
    for ws in wb.worksheets:
        v = _txt(ws.cell(1, 1).value)
        if v.lower().startswith("delivery title"):
            return v.split(":", 1)[-1].strip()
    return ""


def session_key(s):
    """Stable id for one session in a report: date plus start time."""
    return f"{s['session_date']}T{s['start']}"
