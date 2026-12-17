"""Integration tests for the Nuveda attendance routes: /api/attendance/nuveda/preview
and /api/attendance/nuveda."""
import io
import json
from urllib.parse import unquote

import openpyxl

XLSX_CT = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _report_bytes():
    wb = openpyxl.Workbook()
    wb.active.title = "Consolidated Attendance Sheet"
    for title, day, people in (
        ("Kickoff", "23 Nov 2026 10:30 AM-01:00 PM", [("Asha Rao", [("10:30:00", "13:00:00")])]),
        ("Deep Dive", "25 Nov 2026 10:30 AM-01:00 PM", [("Asha Rao", [("10:30:00", "11:00:00")]),
                                                         ("Ben Paul", [("10:30:00", "13:00:00")])]),
    ):
        ws = wb.create_sheet(title)
        for r, (k, v) in enumerate((("Session Title", title), ("Facilitator Name", "Fac"),
                                     ("Actual Session Date & Time", day)), start=1):
            ws.cell(r, 1, k)
            ws.cell(r, 3, v)
        for c, h in enumerate(["Participant", "Email Address", "Attendance Status", "Joining Time", "Leaving Time"], 1):
            ws.cell(10, c, h)
        r = 11
        for name, segs in people:
            ws.cell(r, 1, name)
            ws.cell(r, 3, "Yes")
            for i, (j, l) in enumerate(segs):
                ws.cell(r + i, 4, j)
                ws.cell(r + i, 5, l)
            r += len(segs)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _tracker_bytes():
    wb = openpyxl.Workbook()
    c = wb.active
    c.title = "Consolidated Report"
    c["A1"], c["B1"], c["D1"] = "S.No", "Name", "Kickoff (23-11-26)"
    c["D2"], c["E2"] = "Attendance", "Attentiveness"
    for r, n in ((3, "Asha Rao"), (4, "Ben Paul")):
        c.cell(r, 1, r - 2)
        c.cell(r, 2, n)
    wb.create_sheet("Overall Attendance %")
    wb.create_sheet("Login")
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _files(**extra):
    files = {"tracker": ("Acme_23-11-26.xlsx", _tracker_bytes(), XLSX_CT),
             "report": ("nuveda.xlsx", _report_bytes(), XLSX_CT)}
    files.update(extra)
    return files


class TestNuvedaPreview:
    def test_requires_login(self, client):
        # the session-wide client is shared with admin_client: drop its login cookie
        # for this one call only, then put it back for the tests that follow
        saved = dict(client.cookies)
        client.cookies.clear()
        try:
            r = client.post("/api/attendance/nuveda/preview",
                            files={"report": ("n.xlsx", _report_bytes(), XLSX_CT)})
            assert r.status_code == 401
        finally:
            for k, v in saved.items():
                client.cookies.set(k, v)

    def test_lists_sessions_and_marks_existing(self, admin_client):
        r = admin_client.post("/api/attendance/nuveda/preview", files=_files())
        assert r.status_code == 200, r.text
        sessions = r.json()["sessions"]
        assert [(s["key"], s["already_in_tracker"]) for s in sessions] == [
            ("2026-11-23T10:30", True), ("2026-11-25T10:30", False)]

    def test_without_tracker_nothing_is_existing(self, admin_client):
        r = admin_client.post("/api/attendance/nuveda/preview",
                              files={"report": ("n.xlsx", _report_bytes(), XLSX_CT)})
        assert r.status_code == 200
        assert not any(s["already_in_tracker"] for s in r.json()["sessions"])

    def test_names_sessions_from_program_schedule(self, admin_client):
        p = admin_client.post("/api/programs", json={"name": "Nuveda Prog", "client": "Acme", "project_code": "NV-1",
                                                     "team_member": "T", "mentors": ["Fac"]}).json()
        r = admin_client.post("/api/sessions", json={
            "program_id": p["id"], "date": "2026-11-25", "start_time": "10:30", "end_time": "13:00",
            "topic": "Data Contracts", "mentor_name": "Fac"})
        assert r.status_code == 200, r.text
        r = admin_client.post("/api/attendance/nuveda/preview", files=_files(), data={"program_id": p["id"]})
        assert r.json()["sessions"][1]["suggested_name"] == "Data Contracts"

    def test_rejects_a_non_nuveda_file(self, admin_client):
        r = admin_client.post("/api/attendance/nuveda/preview",
                              files={"report": ("x.xlsx", _tracker_bytes(), XLSX_CT)})
        assert r.status_code == 400
        assert "No session tabs" in r.json()["detail"]


class TestNuvedaProcess:
    def test_adds_new_sessions_and_returns_tracker(self, admin_client):
        r = admin_client.post("/api/attendance/nuveda", files=_files(), data={"threshold": "50"})
        assert r.status_code == 200, r.text
        assert r.headers["content-type"].startswith(XLSX_CT)
        info = json.loads(unquote(r.headers["x-process-info"]))
        assert info["sessions_processed"] == 1
        assert info["skipped"][0]["date"] == "2026-11-23"
        day = info["days"][0]
        assert (day["present"], day["absent"]) == (1, 1)
        assert day["nuveda_yes_below_threshold"] == ["Asha Rao"]
        assert unquote(r.headers["x-output-filename"]) == "Acme_25-11-26.xlsx"
        wb = openpyxl.load_workbook(io.BytesIO(r.content))
        assert wb["Consolidated Report"].cell(1, 7).value == "Deep Dive (25-11-26)"

    def test_selected_sessions_and_names(self, admin_client):
        r = admin_client.post("/api/attendance/nuveda", files=_files(), data={
            "session_keys": ["2026-11-23T10:30", "2026-11-25T10:30"],
            "session_names": ["Kickoff again", "Day 2"]})
        assert r.status_code == 200, r.text
        info = json.loads(unquote(r.headers["x-process-info"]))
        assert [d["session_name"] for d in info["days"]] == ["Kickoff again", "Day 2"]

    def test_names_must_match_keys(self, admin_client):
        r = admin_client.post("/api/attendance/nuveda", files=_files(), data={
            "session_keys": ["2026-11-25T10:30"], "session_names": ["a", "b"]})
        assert r.status_code == 400

    def test_feedback_needs_program(self, admin_client):
        r = admin_client.post("/api/attendance/nuveda",
                              files=_files(feedback=("fb.xlsx", _tracker_bytes(), XLSX_CT)))
        assert r.status_code == 400
        assert "Select a program" in r.json()["detail"]

    def test_nothing_new_is_a_clear_400(self, admin_client):
        r = admin_client.post("/api/attendance/nuveda", files=_files(), data={
            "session_keys": ["2030-01-01T10:00"]})
        assert r.status_code == 400
        assert "Not in this Nuveda report" in r.json()["detail"]

    def test_saves_health_records_for_the_program(self, admin_client):
        p = admin_client.post("/api/programs", json={"name": "Nuveda Health", "client": "Acme",
                                                     "project_code": "NV-2", "team_member": "T",
                                                     "mentors": ["Fac"]}).json()
        r = admin_client.post("/api/attendance/nuveda", files=_files(), data={"program_id": p["id"]})
        assert r.status_code == 200, r.text
        import os
        import pymongo
        recs = list(pymongo.MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]["attendance_records"].find(
            {"program_id": p["id"]}, {"_id": 0}))
        assert [(x["date"], x["attendance_pct"], x["present"], x["enrolled"]) for x in recs] == [
            ("2026-11-25", 50, 1, 2)]
