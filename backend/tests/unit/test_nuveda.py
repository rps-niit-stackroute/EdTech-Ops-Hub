"""Unit tests for the Nuveda LMS attendance flow: nuveda_parser.py (report reading,
login-time maths) and the Nuveda entry points in attendance_processor.py."""
import io
import re
import sys
import zipfile
from datetime import time
from pathlib import Path

import openpyxl
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from nuveda_parser import (
    NuvedaFormatError, parse_nuveda_report, parse_session_window, _window_from_tab_name,
    _parse_clock, _union_minutes, _fix_merge, session_key,
)
from attendance_processor import (
    existing_tracker_dates, preview_nuveda, process_nuveda, NUVEDA_AWAY_FLAG_MINUTES,
)
from datetime import datetime


# ----------------------------- fixtures -----------------------------
SESSION_HEADER = ["Participant", "Email Address", "Employee Code", "Client", "Department", "Job Role",
                  "Attendance Status", "Attendance Remarks", "Joining Time", "Leaving Time",
                  "Session Duration (Minutes)", "Actual Timespent (HH:MM:SS)", "Attendance (%)"]


def _session_tab(wb, title, day_text, facilitator, people, actual=None):
    """people: [(name, email, status, [(join, leave), ...])]"""
    ws = wb.create_sheet(title)
    meta = [("Course Title", title), ("Session Title", f"{title} session"), ("Facilitator Name", facilitator),
            ("Timezone", "(GMT+5:30)"), ("Session Date & Time", day_text),
            ("Actual Timezone", "(GMT+5:30)"), ("Actual Session Date & Time", actual or day_text),
            ("Session Type", "Online")]
    for r, (k, v) in enumerate(meta, start=1):
        ws.cell(r, 1, k)
        ws.cell(r, 3, v)
    for c, h in enumerate(SESSION_HEADER, start=1):
        ws.cell(10, c, h)
    r = 11
    for name, email, status, segs in people:
        ws.cell(r, 1, name)
        ws.cell(r, 2, email)
        ws.cell(r, 7, status)
        if not segs:
            ws.cell(r, 12, "00:00:00")
            r += 1
            continue
        for i, (j, l) in enumerate(segs):
            ws.cell(r + i, 9, j)
            ws.cell(r + i, 10, l)
        r += len(segs)
    return ws


def build_report(reverse_merges=True):
    wb = openpyxl.Workbook()
    summary = wb.active
    summary.title = "Consolidated Attendance Sheet"
    summary["A1"] = "Delivery Title : Acme - Data Program"
    _session_tab(wb, "Kickoff", "23 Nov 2026 10:30 AM-01:00 PM", "Fac Ilitator", [
        ("Asha Rao", "asha.rao@acme.com", "Yes", [("10:20:00", "11:00:00"), ("10:50:00", "13:10:00")]),
        ("Ben Paul", "ben.paul@acme.com", "Yes", [("10:30:00", "10:45:00")]),
        ("Fac Ilitator", "fac@niit.com", "No", [("10:25:00", "13:00:00")]),
        ("Cara Dsouza", "cara.d@acme.com", "Yes", []),
        ("Dev Iyer", "dev.iyer@acme.com", "No", []),
    ])
    _session_tab(wb, "Deep Dive", "25 Nov 2026 10:30 AM-01:00 PM", "Fac Ilitator", [
        ("Asha Rao", "asha.rao@acme.com", "Yes", [("10:30:00", "11:00:00"), ("11:40:00", "13:00:00")]),
        ("Ben Paul", "ben.paul@acme.com", "Yes", [("10:29:00", "13:00:00")]),
        ("Cara Dsouza", "cara.d@acme.com", "Yes", [("10:30:00", "12:30:00")]),
    ])
    buf = io.BytesIO()
    wb.save(buf)
    data = buf.getvalue()
    if not reverse_merges:
        return data
    # Nuveda writes merged ranges back to front ("F11:E14"); openpyxl can't open those.
    zin = zipfile.ZipFile(io.BytesIO(data))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as zout:
        for item in zin.infolist():
            body = zin.read(item.filename)
            if item.filename == "xl/worksheets/sheet2.xml":
                body = body.decode().replace(
                    "</sheetData>", '</sheetData><mergeCells count="1"><mergeCell ref="F11:E12"/></mergeCells>'
                ).encode()
            zout.writestr(item, body)
    return out.getvalue()


def build_tracker(names, existing=(("Kickoff", "23-11-26"),)):
    wb = openpyxl.Workbook()
    c = wb.active
    c.title = "Consolidated Report"
    c["A1"], c["B1"] = "S. No", "Associate Name"
    o = wb.create_sheet("Overall Attendance %")
    o["A1"], o["B1"] = "S.No", "Name"
    login = wb.create_sheet("Login")
    col = 4
    for i, (title, d) in enumerate(existing):
        c.cell(1, col, f"{title} ({d})")
        c.cell(2, col, "Attendance")
        c.cell(2, col + 1, "Attentiveness")
        o.cell(1, 6 + i, f"{title} ({d})")
        o.cell(2, 6 + i, "Attendance")
        login.cell(1, 1 + 5 * i, f"{title} ({d})")
        for k, h in enumerate(["Name", "First Join", "Last Leave", "In-Meeting Duration"]):
            login.cell(3, 1 + 5 * i + k, h)
        col += 3
    for r, n in enumerate(names, start=3):
        c.cell(r, 1, r - 2)
        c.cell(r, 2, n)
        o.cell(r, 1, r - 2)
        o.cell(r, 2, n)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


ROSTER = ["Asha Rao", "Ben Paul", "Cara Dsouza", "Dev Iyer"]


# ----------------------------- parsing helpers -----------------------------
class TestSmallParsers:
    def test_session_window(self):
        assert parse_session_window("23 Nov 2026 10:30 AM-01:00 PM") == (
            datetime(2026, 11, 23).date(), time(10, 30), time(13, 0))

    def test_session_window_with_to(self):
        d, a, b = parse_session_window("2 Dec 2026 09:00 AM to 12:30 PM")
        assert (d.day, a, b) == (2, time(9, 0), time(12, 30))

    def test_session_window_unreadable(self):
        assert parse_session_window("sometime next week") is None
        assert parse_session_window(None) is None

    def test_window_from_tab_name_reads_twelve_hour_end(self):
        assert _window_from_tab_name("23 Nov 2026 10 30-01 00") == (
            datetime(2026, 11, 23).date(), time(10, 30), time(13, 0))

    def test_window_from_tab_name_unreadable(self):
        assert _window_from_tab_name("Sheet1") is None

    @pytest.mark.parametrize("value, expected", [
        ("10:32:54", time(10, 32, 54)),
        ("10:32", time(10, 32)),
        ("1:05 PM", time(13, 5)),
        (time(9, 1, 2), time(9, 1, 2)),
        (datetime(2026, 1, 1, 14, 0, 5), time(14, 0, 5)),
        (0.5, time(12, 0)),
        ("", None),
        (None, None),
        ("soon", None),
    ])
    def test_parse_clock(self, value, expected):
        assert _parse_clock(value) == expected

    def test_fix_merge_reorders_reversed_range(self):
        m = re.match(r'<mergeCell ref="([^"]*)"\s*/>', '<mergeCell ref="F11:E14"/>')
        assert _fix_merge(m) == '<mergeCell ref="E11:F14"/>'

    def test_fix_merge_drops_unreadable_range(self):
        m = re.match(r'<mergeCell ref="([^"]*)"\s*/>', '<mergeCell ref="nonsense"/>')
        assert _fix_merge(m) == ""


class TestUnionMinutes:
    def _dt(self, hhmm):
        h, m = hhmm.split(":")
        return datetime(2026, 11, 23, int(h), int(m))

    def test_overlaps_counted_once(self):
        segs = [(self._dt("10:00"), self._dt("11:00")), (self._dt("10:30"), self._dt("11:30"))]
        assert _union_minutes(segs) == 90

    def test_gaps_not_counted(self):
        segs = [(self._dt("10:00"), self._dt("10:30")), (self._dt("11:00"), self._dt("11:15"))]
        assert _union_minutes(segs) == 45

    def test_clipped_to_window(self):
        segs = [(self._dt("09:50"), self._dt("13:20"))]
        assert _union_minutes(segs, self._dt("10:30"), self._dt("13:00")) == 150

    def test_segment_entirely_outside_window_ignored(self):
        segs = [(self._dt("10:00"), self._dt("10:20"))]
        assert _union_minutes(segs, self._dt("10:30"), self._dt("13:00")) == 0

    def test_empty(self):
        assert _union_minutes([]) == 0


# ----------------------------- whole report -----------------------------
class TestParseReport:
    def test_opens_report_with_reversed_merges(self):
        report = parse_nuveda_report(build_report(reverse_merges=True))
        assert [s["session_date"] for s in report["sessions"]] == ["2026-11-23", "2026-11-25"]
        assert report["delivery_title"] == "Acme - Data Program"

    def test_login_time_is_union_clipped_to_session(self):
        s = parse_nuveda_report(build_report())["sessions"][0]
        asha = next(p for p in s["participants"] if p["raw"] == "Asha Rao")
        # 10:20-11:00 and 10:50-13:10 overlap -> one stretch 10:20-13:10, clipped to 10:30-13:00
        assert asha["minutes"] == 150
        assert asha["raw_minutes"] == 170
        assert asha["logins"] == 2
        assert asha["first_join"] == "11/23/26, 10:20:00 AM"
        assert asha["last_leave"] == "11/23/26, 1:10:00 PM"
        assert s["session_minutes"] == 150
        assert (s["start"], s["end"]) == ("10:30", "13:00")

    def test_away_minutes_measures_the_gap(self):
        s = parse_nuveda_report(build_report())["sessions"][1]
        asha = next(p for p in s["participants"] if p["raw"] == "Asha Rao")
        assert asha["minutes"] == 110
        assert asha["away_minutes"] == 40

    def test_facilitator_left_out(self):
        s = parse_nuveda_report(build_report())["sessions"][0]
        assert "Fac Ilitator" not in [p["raw"] for p in s["participants"]]
        assert s["excluded"] == ["Fac Ilitator"]

    def test_no_login_people_are_absent_and_manual_yes_is_flagged(self):
        s = parse_nuveda_report(build_report())["sessions"][0]
        names = [p["raw"] for p in s["participants"]]
        assert "Cara Dsouza" not in names and "Dev Iyer" not in names
        assert s["marked_no_login"] == ["Cara Dsouza"]

    def test_not_a_nuveda_report(self):
        wb = openpyxl.Workbook()
        wb.active["A1"] = "hello"
        buf = io.BytesIO()
        wb.save(buf)
        with pytest.raises(NuvedaFormatError):
            parse_nuveda_report(buf.getvalue())

    def test_not_an_xlsx(self):
        with pytest.raises(NuvedaFormatError):
            parse_nuveda_report(b"not a zip")

    def test_falls_back_to_tab_name_for_the_date(self):
        wb = openpyxl.Workbook()
        _session_tab(wb, "02 Dec 2026 10 30-01 00", "", "X", [("Asha Rao", "a@x.com", "Yes", [("10:30:00", "11:00:00")])],
                     actual="")
        buf = io.BytesIO()
        wb.save(buf)
        s = parse_nuveda_report(buf.getvalue())["sessions"][0]
        assert (s["session_date"], s["start"], s["end"]) == ("2026-12-02", "10:30", "13:00")

    def test_session_without_any_date_is_an_error(self):
        wb = openpyxl.Workbook()
        _session_tab(wb, "Untitled", "", "X", [], actual="")
        buf = io.BytesIO()
        wb.save(buf)
        with pytest.raises(NuvedaFormatError):
            parse_nuveda_report(buf.getvalue())

    def test_session_key(self):
        assert session_key({"session_date": "2026-11-23", "start": "10:30"}) == "2026-11-23T10:30"


# ----------------------------- tracker side -----------------------------
class TestExistingTrackerDates:
    def test_reads_dates_from_consolidated_headers(self):
        wb = openpyxl.load_workbook(io.BytesIO(build_tracker(ROSTER, existing=[("Kickoff​", "23-11-26"),
                                                                               ("Next", "1-12-26")])))
        assert existing_tracker_dates(wb) == {"2026-11-23", "2026-12-01"}

    def test_empty_tracker(self):
        wb = openpyxl.load_workbook(io.BytesIO(build_tracker(ROSTER, existing=())))
        assert existing_tracker_dates(wb) == set()


class TestPreview:
    def test_marks_sessions_already_in_tracker(self):
        pv = preview_nuveda(build_tracker(ROSTER), build_report())
        assert [(s["date"], s["already_in_tracker"]) for s in pv["sessions"]] == [
            ("2026-11-23", True), ("2026-11-25", False)]
        assert pv["sessions"][1]["logged_in"] == 3

    def test_suggests_schedule_topic_over_nuveda_title(self):
        pv = preview_nuveda(None, build_report(), {"2026-11-25": "Data Contracts"})
        assert pv["sessions"][1]["suggested_name"] == "Data Contracts"
        assert pv["sessions"][0]["suggested_name"] == "Kickoff session"


class TestProcessNuveda:
    def _run(self, **kw):
        return process_nuveda(build_tracker(ROSTER), "Acme_Tracker_23-11-26.xlsx", build_report(), 50, **kw)

    def test_skips_dates_already_in_tracker_by_default(self):
        out, name, summary = self._run()
        assert summary["sessions_processed"] == 1
        assert summary["skipped"] == [{"date": "2026-11-23", "title": "Kickoff session"}]
        assert name == "Acme_Tracker_25-11-26.xlsx"

    def test_writes_tracker_in_the_teams_format(self):
        out, _, _ = self._run()
        wb = openpyxl.load_workbook(io.BytesIO(out))
        c = wb["Consolidated Report"]
        # existing session in D:E, then a gap column, then the new pair in G:H
        assert c.cell(1, 7).value == "Deep Dive session (25-11-26)"
        assert (c.cell(2, 7).value, c.cell(2, 8).value) == ("Attendance", "Attentiveness")
        att = {c.cell(r, 2).value: (c.cell(r, 7).value, c.cell(r, 8).value) for r in range(3, 7)}
        # Asha 110 of 150 min (73%) -> present; attentiveness vs the longest stay (Ben, 150)
        assert att["Asha Rao"] == ("Yes", 0.73)
        assert att["Ben Paul"] == ("Yes", 1.0)
        assert att["Cara Dsouza"] == ("Yes", 0.8)
        assert att["Dev Iyer"] == ("No", 0.0)
        login = wb["Login"]
        assert login.cell(1, 6).value == "Deep Dive session (25-11-26)"
        assert login.cell(4, 6).value == "Asha Rao"
        assert login.cell(4, 9).value == "1h 50m"

    def test_checks_reported_per_day(self):
        _, _, summary = self._run(selected_keys=["2026-11-23T10:30", "2026-11-25T10:30"])
        kickoff, deep = summary["days"]
        # Ben logged in 15 of 150 minutes; Nuveda still says Yes
        assert kickoff["nuveda_yes_below_threshold"] == ["Ben Paul"]
        assert kickoff["nuveda_marked_no_login"] == ["Cara Dsouza"]
        assert kickoff["excluded_facilitators"] == ["Fac Ilitator"]
        assert kickoff["present"] == 1 and kickoff["absent"] == 3
        assert deep["left_mid_session"] == [{"name": "Asha Rao", "away_minutes": 40, "logins": 2}]
        assert NUVEDA_AWAY_FLAG_MINUTES == 15

    def test_custom_names(self):
        out, _, summary = self._run(selected_keys=["2026-11-25T10:30"], names_by_key={"2026-11-25T10:30": "Day 2"})
        assert summary["days"][0]["session_name"] == "Day 2"
        assert openpyxl.load_workbook(io.BytesIO(out))["Consolidated Report"].cell(1, 7).value == "Day 2 (25-11-26)"

    def test_threshold_applies(self):
        _, _, summary = process_nuveda(build_tracker(ROSTER), "t.xlsx", build_report(), 80)
        assert summary["days"][0]["present"] == 2  # Asha's 73% now falls short

    def test_unknown_session_key_rejected(self):
        with pytest.raises(ValueError, match="Not in this Nuveda report"):
            self._run(selected_keys=["2030-01-01T10:00"])

    def test_nothing_new_is_an_error(self):
        tracker = build_tracker(ROSTER, existing=[("Kickoff", "23-11-26"), ("Deep Dive", "25-11-26")])
        with pytest.raises(ValueError, match="already in the tracker"):
            process_nuveda(tracker, "t.xlsx", build_report(), 50)

    def test_feedback_only_run_allowed_when_nothing_new(self):
        tracker_wb = openpyxl.load_workbook(io.BytesIO(
            build_tracker(ROSTER, existing=[("Kickoff", "23-11-26"), ("Deep Dive", "25-11-26")])))
        tracker_wb.create_sheet("Feedback").append(
            ["Sno", "Date", "Module Name", "Faculty", "Participant Name", "Key takeaway", "Rating", "Any other feedback"])
        buf = io.BytesIO()
        tracker_wb.save(buf)
        fb = openpyxl.Workbook()
        fb.active.append(["Completion time", "Participant Name", "Key takeaway", "Rating scale", "Specific", "Other"])
        fb.active.append([datetime(2026, 11, 25, 12, 40), "Asha Rao", "Contracts", "Excellent", "", ""])
        fbuf = io.BytesIO()
        fb.save(fbuf)
        _, _, summary = process_nuveda(buf.getvalue(), "t.xlsx", build_report(), 50, feedback_bytes=fbuf.getvalue(),
                                       sessions_by_date={"2026-11-25": {"module_name": "Deep Dive", "faculty": "F"}})
        assert summary["sessions_processed"] == 0
        assert summary["feedback"]["added"] == 1
