"""Processing a day the tracker already has rewrites it in place instead of adding it again."""
import io

import openpyxl
from openpyxl.styles import PatternFill

from attendance_processor import preview_nuveda, process_attendance, process_attendance_batch
from tests.unit.test_nuveda import ROSTER, build_report, build_tracker


def tracker(*names):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Consolidated Report"
    ws["A1"], ws["B1"] = "S.No", "Name"
    for i, n in enumerate(names, start=1):
        ws.cell(i + 2, 1, i)
        ws.cell(i + 2, 2, n)
    ov = wb.create_sheet("Overall Attendance %")
    ov["B1"] = "Name"
    for i, n in enumerate(names, start=1):
        ov.cell(i + 2, 2, n)
    wb.create_sheet("Login")
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def teams(**minutes):
    rows = "".join(f"{n},1/13/27 10:00 AM,1/13/27 11:00 AM,{m}m,\n" for n, m in minutes.items())
    return ("Summary\nMeeting Start Time,1/13/27, 10:00:00 AM\nMeeting Duration,60m\n\n3. In-Meeting Activities\n"
            "Name,First Join,Last Leave,In-Meeting Duration,Attentiveness\n" + rows).encode("utf-16")


def run(tr, name, day="2027-01-13", **minutes):
    out, _, info = process_attendance(tr, "t.xlsx", teams(**minutes), "a.csv", name, day, 50)
    return out, info


def headers(data, sheet):
    ws = openpyxl.load_workbook(io.BytesIO(data))[sheet]
    return [ws.cell(1, c).value for c in range(1, ws.max_column + 1) if "(" in str(ws.cell(1, c).value or "")]


def column(data, sheet, col, rows):
    ws = openpyxl.load_workbook(io.BytesIO(data))[sheet]
    return [ws.cell(r, col).value for r in rows]


def test_same_session_is_replaced_on_every_sheet():
    first, info = run(tracker("Asha", "Ben"), "Module 1", Asha=60, Ben=60)
    assert info["replaced_in_tracker"] is False
    second, info = run(first, "module 1 ", Asha=60)
    assert info["replaced_in_tracker"] is True and info["same_day_columns"] == []
    for sheet in ("Consolidated Report", "Overall Attendance %", "Login"):
        assert len(headers(second, sheet)) == 1, sheet
    wb = openpyxl.load_workbook(io.BytesIO(second))
    assert wb["Consolidated Report"].max_column == openpyxl.load_workbook(io.BytesIO(first))["Consolidated Report"].max_column
    ws = wb["Consolidated Report"]
    att = next(c for c in range(1, ws.max_column + 1) if "(" in str(ws.cell(1, c).value or ""))
    assert [ws.cell(r, att).value for r in (3, 4)] == ["Yes", "No"]
    assert ws.cell(4, att).fill.patternType == "solid" and ws.cell(3, att).fill.patternType != "solid"
    # Ben logged in the first time only: his old login row is gone
    assert column(second, "Login", 1, (4, 5)) == ["Asha", None]


def test_other_sessions_are_left_alone():
    a, _ = run(tracker("Asha"), "Module 1", day="2027-01-13", Asha=60)
    b, _ = run(a, "Module 2", day="2027-01-14", Asha=60)
    c, info = run(b, "Module 1", day="2027-01-13", Ben=60)
    assert info["replaced_in_tracker"] is True
    assert headers(c, "Consolidated Report") == ["Module 1 (13-01-27)", "Module 2 (14-01-27)"]
    ws = openpyxl.load_workbook(io.BytesIO(c))["Overall Attendance %"]
    assert {ws.cell(1, x).value: ws.cell(3, x).value for x in (3, 4)} == {
        "Module 1 (13-01-27)": "No", "Module 2 (14-01-27)": "Yes"}


def test_a_different_module_that_day_is_added_and_pointed_out():
    a, _ = run(tracker("Asha"), "Module 1", Asha=60)
    b, info = run(a, "Module 2", Asha=60)
    assert info["replaced_in_tracker"] is False
    assert info["same_day_columns"] == ["Module 1 (13-01-27)"]
    assert headers(b, "Consolidated Report") == ["Module 1 (13-01-27)", "Module 2 (13-01-27)"]


def test_tracker_formatting_survives_a_replace():
    wb = openpyxl.load_workbook(io.BytesIO(run(tracker("Asha"), "Module 1", Asha=60)[0]))
    ws = wb["Consolidated Report"]
    att = next(c for c in range(1, ws.max_column + 1) if "(" in str(ws.cell(1, c).value or ""))
    ws.cell(1, att).fill = PatternFill("solid", fgColor="00B050")
    buf = io.BytesIO()
    wb.save(buf)
    out, _ = run(buf.getvalue(), "Module 1", Asha=60)
    assert openpyxl.load_workbook(io.BytesIO(out))["Consolidated Report"].cell(1, att).fill.fgColor.rgb == "0000B050"


def test_each_learners_yes_no_is_returned_for_the_records():
    _, info = run(tracker("Asha", "Ben"), "Module 1", Asha=60, Ben=10)
    assert info["learners"] == [{"name": "Asha", "present": True}, {"name": "Ben", "present": False}]


def test_each_session_in_a_batch_keeps_its_own_length():
    sessions = [{"bytes": teams(Asha=30), "filename": "a.csv", "session_name": n, "session_date_iso": "2027-01-13",
                 "scheduled_minutes": m} for n, m in (("Module 1", 30), ("Module 2", None))]
    _, _, summary = process_attendance_batch(tracker("Asha"), "t.xlsx", sessions, 80)
    assert [d["session_minutes"] for d in summary["days"]] == [30, 60]
    assert [d["present"] for d in summary["days"]] == [1, 0]


def test_nuveda_second_session_of_a_day_is_not_hidden_by_the_first():
    report = openpyxl.load_workbook(io.BytesIO(build_report(reverse_merges=False)))
    tab = report["Deep Dive"]
    for row in tab.iter_rows(max_row=9):
        for c in row:
            if isinstance(c.value, str) and "25 Nov 2026" in c.value:
                c.value = c.value.replace("25 Nov 2026 10:30 AM", "23 Nov 2026 02:30 PM").replace("01:00 PM", "05:00 PM")
    buf = io.BytesIO()
    report.save(buf)
    pv = preview_nuveda(build_tracker(ROSTER, existing=[("Kickoff session", "23-11-26")]), buf.getvalue())
    assert [(s["date"], s["already_in_tracker"]) for s in pv["sessions"]] == [("2026-11-23", True), ("2026-11-23", False)]
