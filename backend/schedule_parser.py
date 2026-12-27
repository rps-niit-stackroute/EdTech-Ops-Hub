"""Parse program schedule Excel -> list of session dicts."""
import io
import re
import openpyxl

from excel_utils import parse_date_flexible, parse_time_to_24h, parse_duration_to_minutes


def _cell_str(c):
    return "" if c is None else str(c).strip()


def _find_header_row(rows):
    """Search the first 15 rows for one containing 'date' (or the bare cell 'day',
    used as a stand-in for it in some templates — checked as a whole-cell match,
    not a substring, so an unrelated 'Day of Week' column never counts) plus a
    schedule-related column."""
    for i, r in enumerate(rows[:15]):
        low = [_cell_str(c).lower() for c in r]
        if any(x == "date" or "date" in x or x == "day" for x in low) and any(
            ("time" in x or "start" in x or "session" in x or "topic" in x or "module" in x) for x in low
        ):
            return i
    return 0


def _row_has_date(r):
    """Whether any cell in this row parses as a real date — the signal that it's
    a data row rather than another slice of a multi-row header, regardless of
    which column the date ends up living in once the header is known."""
    return bool(r) and any(parse_date_flexible(c) for c in r)


def _header_block(rows, anchor_idx):
    """Some templates smear one logical header across the row right before or
    right after the detected anchor row — e.g. a 'Module' category label sitting
    a row above the 'Day / Time / Mentor' sub-header it actually belongs to.
    Pull in either neighbour, but only if it doesn't itself look like the first
    data row. Returns (start, end) — end exclusive — of the header block."""
    start = anchor_idx
    if start > 0 and rows[start - 1] is not None and not _row_has_date(rows[start - 1]):
        start -= 1
    end = anchor_idx + 1
    if end < len(rows) and rows[end] is not None and not _row_has_date(rows[end]):
        end += 1
    return start, end


def _merged_header(rows, anchor_idx, start, end):
    """One header row, built from the block found by _header_block. The anchor
    row's own values always win; a neighbour row only fills in columns the
    anchor left blank — so a single-row header with an unrelated title row
    above it (common, and already working) is never overwritten by that title
    text, while a genuinely split header (this fix's actual target) still gets
    every column filled in from whichever row carries it."""
    anchor = rows[anchor_idx] or ()
    neighbours = [rows[i] for i in range(start, end) if i != anchor_idx and rows[i] is not None]
    ncols = max([len(anchor)] + [len(r) for r in neighbours], default=0)
    header = []
    for ci in range(ncols):
        label = _cell_str(anchor[ci]) if ci < len(anchor) else ""
        if not label:
            for r in neighbours:
                if ci < len(r) and _cell_str(r[ci]):
                    label = _cell_str(r[ci])
                    break
        header.append(label.lower())
    return header


def _find_col(header, *keys):
    for ci, h in enumerate(header):
        for k in keys:
            if k in h:
                return ci
    return None


# Words that mark a date column as the original plan rather than when the session
# actually runs, e.g. 'Planned Date' / 'Expected Date' next to 'Actual Date'.
_PLANNED_WORDS = ("planned", "expected", "original", "baseline", "tentative", "proposed")


def _is_planned_header(h):
    return "date" in h and any(w in h for w in _PLANNED_WORDS)


def _find_date_col(header):
    """The date the session actually runs on. Schedules that track a plan carry both
    'Planned Date' (or 'Expected Date') and 'Actual Date': the actual one is always
    the session date, whichever order the columns are in. Otherwise the first 'Date'
    column that isn't a planned one; failing that, any 'Date' column (a schedule
    whose only date is labelled 'Planned Date' still uploads, as it always did); and
    a few templates use a bare 'Day' instead — matched as a whole cell, never a
    substring, so an unrelated 'Day of Week'/'Weekday' column is never mistaken for it."""
    col = _find_col(header, "actual date")
    if col is not None:
        return col
    for ci, h in enumerate(header):
        if "date" in h and not _is_planned_header(h):
            return ci
    col = _find_col(header, "date")
    if col is not None:
        return col
    for ci, h in enumerate(header):
        if h.strip() == "day":
            return ci
    return None


def _find_planned_date_col(header, date_col):
    """The planned/expected date, kept only to measure how far a session has moved
    from the plan. None when there is no separate planned column."""
    for ci, h in enumerate(header):
        if ci != date_col and _is_planned_header(h):
            return ci
    return None


def _find_columns(header):
    date_col = _find_date_col(header)
    return {
        "date": date_col,
        "planned_date": _find_planned_date_col(header, date_col),
        "start": _find_col(header, "start"),
        "end": _find_col(header, "end"),
        "time": _find_col(header, "session time", "time"),
        "topic": _find_col(header, "topic", "session name", "course module", "module", "session/topic"),
        "duration": _find_col(header, "duration", "hours", "session duration",
                              "duration (mins)", "duration (hrs)", "hrs"),
        "mentor_cols": [ci for ci, h in enumerate(header)
                       if "mentor" in h or "trainer" in h or "faculty" in h],
    }


def _cell(r, col):
    return r[col] if col is not None and col < len(r) else None


def _parse_start_end(r, cols):
    start = end = None
    start_raw = _cell(r, cols["start"])
    if start_raw is not None:
        start = parse_time_to_24h(start_raw)
    end_raw = _cell(r, cols["end"])
    if end_raw is not None:
        end = parse_time_to_24h(end_raw)
    if start is None or end is None:
        rng = _cell_str(_cell(r, cols["time"]))
        # Alternation kept free of surrounding \s* (avoids a backtracking-prone shape) —
        # parse_time_to_24h already strips whitespace from each side itself.
        parts = re.split(r'-|to|–|—', rng, maxsplit=1)
        if len(parts) == 2:
            start = start or parse_time_to_24h(parts[0])
            end = end or parse_time_to_24h(parts[1])
    return start or "00:00", end or start or "00:00"


def _parse_duration(r, cols):
    raw_dur = _cell(r, cols["duration"])
    if raw_dur is None or not str(raw_dur).strip():
        return None
    if isinstance(raw_dur, (int, float)):
        return round(float(raw_dur), 2)
    raw_s = str(raw_dur).strip()
    if re.fullmatch(r"\d+(?:\.\d+)?", raw_s):
        return round(float(raw_s), 2)
    return round(parse_duration_to_minutes(raw_s) / 60.0, 2)


def _parse_mentors(r, cols):
    mentors = []
    for mc in cols["mentor_cols"]:
        if mc < len(r):
            val = _cell_str(r[mc])
            if val:
                mentors.extend(p.strip() for p in re.split(r'[,/]', val) if p.strip())
    return mentors or [""]


_SKIP_SHEET_WORDS = ("example", "sample", "how to", "instruction", "guide", "read me", "readme")


def _is_reference_sheet(title):
    """Tabs that hold worked examples or instructions rather than a real schedule (the
    team's upload template ships with 'How to fill' and 'Example' tabs). If one of these
    was the open tab, the 'Schedule' tab wins, so a filled-in example is never
    uploaded in place of the real schedule."""
    t = (title or "").strip().lower()
    return any(w in t for w in _SKIP_SHEET_WORDS)


def parse_schedule(file_bytes):
    """Return list of {date, planned_date, start_time, end_time, duration, topic, mentor_name}.
    planned_date is None unless the sheet has a separate Planned/Expected Date column.
    Handles separate Start/End columns or a combined time-range column, multi-mentor cells.

    Which tab: the one that was open when the file was saved, as before, as long as it
    has sessions on it. The team's upload template keeps the real data on a tab named
    'Schedule' next to 'How to fill' and 'Example' tabs, so when the open tab has no
    sessions, or is an example/instructions tab, the 'Schedule' tab is read instead.
    Only a tab named 'Schedule' is ever used as that fallback, never just any tab with
    dates on it: a multi-program master calendar has one tab per program, and silently
    pulling in another program's sessions would be far worse than an empty upload."""
    wb = openpyxl.load_workbook(io.BytesIO(file_bytes), data_only=True)
    active = wb.active
    active_is_reference = _is_reference_sheet(active.title)
    if not active_is_reference:
        sessions = _parse_sheet(active)
        if sessions:
            return sessions
    schedule_tab = next((ws for ws in wb.worksheets
                         if ws is not active and ws.title.strip().lower() == "schedule"), None)
    if schedule_tab is not None:
        return _parse_sheet(schedule_tab)
    # No 'Schedule' tab to fall back to: behave exactly as before and read the open tab.
    return _parse_sheet(active) if active_is_reference else []


def _parse_sheet(ws):
    """Every session on one worksheet, or [] if it has none."""
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return []

    header_idx = _find_header_row(rows)
    block_start, block_end = _header_block(rows, header_idx)
    header = _merged_header(rows, header_idx, block_start, block_end)
    cols = _find_columns(header)

    sessions = []
    for r in rows[block_end:]:
        if r is None:
            continue
        date_iso = parse_date_flexible(_cell(r, cols["date"]))
        if not date_iso:
            continue

        start, end = _parse_start_end(r, cols)
        topic = _cell_str(_cell(r, cols["topic"]))
        duration = _parse_duration(r, cols)
        planned_iso = parse_date_flexible(_cell(r, cols["planned_date"]))

        for mentor in _parse_mentors(r, cols):
            sessions.append({
                "date": date_iso,
                "planned_date": planned_iso,
                "start_time": start,
                "end_time": end,
                "duration": duration,
                "topic": topic,
                "mentor_name": mentor,
                # Whether the sheet has a mentor column at all: a blank cell in one means
                # "nobody", which is not the same as a schedule that never says.
                "mentor_listed": bool(cols["mentor_cols"]),
            })
    return sessions
