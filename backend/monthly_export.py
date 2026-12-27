"""The month as an Excel workbook: a Session Count sheet, then one attendance sheet per
program, all in the same layout.

Figures are written as values, not formulas: this is a record of what the tool counted on
the day it was downloaded, and formulas written without Excel show as blank in previews and
Protected View until the file is opened for editing."""
import io
import re
from datetime import date

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.properties import PageSetupProperties

from excel_utils import sanitize_excel_value

_FONT = "Arial"
_HEAD = PatternFill("solid", fgColor="1F2937")
_SOFT = PatternFill("solid", fgColor="F3F4F6")
_PENDING = PatternFill("solid", fgColor="FEF3C7")
_LINE = Side(style="thin", color="D1D5DB")
_BOX = Border(left=_LINE, right=_LINE, top=_LINE, bottom=_LINE)

COUNT_COLUMNS = ["S.No", "Client", "Ops Lead", "Program Name", "Completed", "Pending",
                 "Total Sessions", "Needs Checking"]
FIRST_SESSION_COL = 6  # after S.No, Participant, Sessions held, Sessions attended, Attendance %


def _put(ws, row, col, value, bold=False, color="111827", fill=None, align="center", fmt=None, box=True, wrap=True):
    c = ws.cell(row=row, column=col, value=sanitize_excel_value(value))
    c.font = Font(name=_FONT, size=10, bold=bold, color=color)
    c.alignment = Alignment(horizontal=align, vertical="center", wrap_text=wrap)
    if box:
        c.border = _BOX
    if fill:
        c.fill = fill
    if fmt:
        c.number_format = fmt
    return c


def _finish(ws, widths, freeze):
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = freeze
    ws.sheet_view.showGridLines = False
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)


def _count_sheet(ws, month_label, programs):
    ws.title = "Session Count"
    _put(ws, 1, 1, f"{month_label} Session Count", bold=True, align="left", box=False, wrap=False)
    for i, h in enumerate(COUNT_COLUMNS, start=1):
        _put(ws, 3, i, h, bold=True, color="FFFFFF", fill=_HEAD)
    r = 4
    for n, p in enumerate(programs, start=1):
        c = p["counts"]
        for col, v in enumerate((n, p["client"], p["owner"], p["name"], c["completed"], c["pending"],
                                 c["total"], c["checking"]), start=1):
            _put(ws, r, col, v, align="left" if col in (2, 3, 4) else "center")
        r += 1
    for col in (1, 2, 3):
        _put(ws, r, col, None, fill=_SOFT)
    _put(ws, r, 4, "Total", bold=True, fill=_SOFT, align="right")
    for col, k in enumerate(("completed", "pending", "total", "checking"), start=5):
        _put(ws, r, col, sum(p["counts"][k] for p in programs), bold=True, fill=_SOFT)
    for i, line in enumerate((
            "Completed: the session date has passed and attendance is recorded.",
            "Pending: on the schedule for this month, but no attendance yet.",
            "Needs Checking: kick-offs, reserve slots, introspects and activity sessions, or no mentor or module name. "
            "Not in the total until an administrator says it counts.",
    ), start=r + 2):
        _put(ws, i, 1, line, color="6B7280", align="left", box=False, wrap=False)
    _finish(ws, (7, 18, 18, 40, 12, 12, 14, 14), "A4")


def _tab_name(name, used):
    """A valid, unique sheet name: Excel allows 31 characters, no []:*?/\\ and ignores case.
    A long name is cut in the middle, so an ending like "Batch 2" still tells the tabs apart."""
    base = "".join(" " if ch in "[]:*?/\\" else ch for ch in name)
    base = " ".join(base.split()).strip("'")
    ending = re.search(r"(?: [^\W\d]{1,8})? \w{0,3}\d{1,3}$", base)
    if len(base) > 31 and ending:
        base = base[:31 - len(ending[0])].rstrip(" -–") + ending[0]
    base = base[:31].strip() or "Program"
    out, n = base, 2
    while out.lower() in used:
        suffix = f" ({n})"
        out = base[:31 - len(suffix)].strip() + suffix
        n += 1
    used.add(out.lower())
    return out


def _name_key(name):
    return " ".join(str(name or "").casefold().split())


def _participants(sessions):
    """Everyone enrolled in any of the month's sessions, in the tracker's own order."""
    seen = {}
    for s in sessions:
        for x in (s["record"] or {}).get("learners") or []:
            seen.setdefault(_name_key(x["name"]), x["name"])
    return seen


def _attendance_sheet(ws, month_label, p):
    counted = [s for s in p["sessions"] if s["bucket"] in ("completed", "pending")]
    people = _participants(counted)
    c = p["counts"]
    for r, (k, v) in enumerate((("Client", p["client"]), ("Program", p["name"]), ("Month", month_label),
                                ("Participants", len(people)), ("Sessions completed", c["completed"]),
                                ("Sessions pending", c["pending"])), start=1):
        _put(ws, r, 2, k, bold=True, fill=_SOFT, align="left")
        _put(ws, r, 3, v, align="left", wrap=False)

    for col, h in enumerate(("S.No", "Participant", "Sessions held", "Sessions attended", "Attendance %"), start=1):
        for r in range(8, 11):
            ws.cell(row=r, column=col).border = _BOX
        _put(ws, 8, col, h, bold=True, color="FFFFFF", fill=_HEAD)
        ws.merge_cells(start_row=8, start_column=col, end_row=10, end_column=col)
    first, last = 11, 10 + len(people)

    no_names = []
    marks = {k: 0 for k in people}
    for i, s in enumerate(counted):
        col = FIRST_SESSION_COL + i
        done, record = s["bucket"] == "completed", s["record"]
        _put(ws, 8, col, s["module"] or "(no module name)", bold=True, color="FFFFFF", fill=_HEAD)
        _put(ws, 9, col, date.fromisoformat(s["date"]), bold=True, color="FFFFFF", fill=_HEAD, fmt="dd-mmm-yyyy")
        _put(ws, 10, col, "Completed" if done else "Pending", bold=True, fill=_SOFT if done else _PENDING,
             color="111827" if done else "92400E")
        said = {_name_key(x["name"]): x["present"] for x in (record or {}).get("learners") or []}
        for r, k in enumerate(people, start=first):
            v = None if k not in said else ("Yes" if said[k] else "No")
            _put(ws, r, col, v, bold=v == "No", color="B91C1C" if v == "No" else "111827",
                 fill=None if done else _PENDING)
            marks[k] += v == "Yes" and done
        present = None
        if record is not None:
            present = sum(said.values()) if said else record.get("present", 0)
            if not said:
                no_names.append(s)
        _put(ws, last + 1, col, present, bold=True, fill=_SOFT)

    # Out of the sessions there is a Yes/No list for, so a day saved before names were kept
    # doesn't look like an absence.
    held = sum(1 for s in counted if s["bucket"] == "completed" and s not in no_names and s["record"] is not None)
    for r, (k, name) in enumerate(people.items(), start=first):
        _put(ws, r, 1, r - first + 1)
        _put(ws, r, 2, name, align="left")
        _put(ws, r, 3, held)
        _put(ws, r, 4, marks[k])
        _put(ws, r, 5, marks[k] / held if held else 0, fmt="0%")
    for col in (1, 3, 4, 5):
        _put(ws, last + 1, col, None, fill=_SOFT)
    _put(ws, last + 1, 2, "Present that day", bold=True, fill=_SOFT, align="right")

    foot = []
    if no_names:
        foot.append("No Yes/No list for " + ", ".join(date.fromisoformat(s["date"]).strftime("%d %b") for s in no_names)
                    + ": saved before participant names were kept. Process that day again to fill it in.")
    elif held != c["completed"]:
        foot.append("Sessions held counts the days that have a Yes/No list.")
    if c["checking"]:
        foot.append(f"{c['checking']} more session{'s are' if c['checking'] > 1 else ' is'} waiting under Needs Checking "
                    "and not shown here.")
    for i, line in enumerate(foot, start=last + 3):
        _put(ws, i, 1, line, color="6B7280", align="left", box=False, wrap=False)
    ws.row_dimensions[8].height = 45
    _finish(ws, [7, 28, 24, 12, 13] + [20] * len(counted), "F11")


def build_monthly_excel(month_label, programs):
    """programs: [{name, client, owner, counts, sessions}], sessions being assessed ones
    (see delivery_status.assess) for that month in date order."""
    wb = openpyxl.Workbook()
    _count_sheet(wb.active, month_label, programs)
    used = {"session count"}
    for p in programs:
        client, name = p["client"].strip(), p["name"].strip()
        title = name if not client or client.lower() in name.lower() else f"{client} - {name}"
        _attendance_sheet(wb.create_sheet(_tab_name(title, used)), month_label, p)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
