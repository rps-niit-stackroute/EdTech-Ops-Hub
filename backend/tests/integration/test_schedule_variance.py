"""Integration tests for schedule variance: planned vs actual session dates."""
import io
import uuid

import openpyxl

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _schedule_xlsx(mentor):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["S. No.", "Planned Date", "Planned Day", "Actual Date", "Actual Day", "Variance",
               "Module", "Time (IST)", "Mentor"])
    ws.append([1, "2031-03-03", "Monday", "2031-03-03", "Monday", 0, "Kick-off", "9:30 AM-12:30 PM", mentor])
    ws.append([2, "2031-03-05", "Wednesday", "2031-03-10", "Monday", -5, "Module 2", "9:30 AM-12:30 PM", mentor])
    ws.append([3, None, None, "2031-03-12", "Wednesday", None, "Added recap", "9:30 AM-12:30 PM", mentor])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _upload_and_commit(admin_client, program_id, mentor):
    r = admin_client.post(f"/api/programs/{program_id}/schedule",
                          files={"file": ("plan.xlsx", _schedule_xlsx(mentor), XLSX)})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["conflicts"] == []
    assert [s["planned_date"] for s in body["clean"]] == ["2031-03-03", "2031-03-05", None]
    r = admin_client.post(f"/api/programs/{program_id}/sessions/bulk", json={"sessions": body["clean"]})
    assert r.status_code == 200 and r.json()["inserted"] == 3
    return admin_client.get(f"/api/programs/{program_id}").json()


class TestScheduleVariance:
    def test_upload_stores_planned_dates_and_reports_variance(self, admin_client, new_program):
        mentor = f"IT_Variance_{uuid.uuid4().hex[:6]}"
        detail = _upload_and_commit(admin_client, new_program["id"], mentor)
        by_topic = {s["topic"]: s for s in detail["sessions"]}
        assert by_topic["Kick-off"]["variance_days"] == 0
        assert by_topic["Module 2"]["date"] == "2031-03-10"         # actual date is the session date
        assert by_topic["Module 2"]["variance_days"] == 5            # 5 days late
        assert by_topic["Added recap"]["variance_days"] is None      # never planned
        v = detail["variance"]
        assert (v["tracked"], v["untracked"], v["on_plan"], v["delayed"]) == (2, 1, 1, 1)
        assert v["max_delay_days"] == 5
        assert v["end_slip_days"] == 7     # last session 12 Mar (the added recap) vs last planned 5 Mar

    def test_moving_a_session_recalculates_variance(self, admin_client, new_program):
        mentor = f"IT_Variance_{uuid.uuid4().hex[:6]}"
        detail = _upload_and_commit(admin_client, new_program["id"], mentor)
        late = next(s for s in detail["sessions"] if s["topic"] == "Module 2")

        r = admin_client.put(f"/api/sessions/{late['id']}", json={"date": "2031-03-06"})
        assert r.status_code == 200, r.text
        assert r.json()["variance_days"] == 1                        # pulled back: 5 -> 1
        assert r.json()["planned_date"] == "2031-03-05"              # the plan itself is untouched

        v = admin_client.get(f"/api/programs/{new_program['id']}").json()["variance"]
        assert v["max_delay_days"] == 1 and v["delayed"] == 1

    def test_planned_date_can_be_set_and_cleared_by_hand(self, admin_client, new_program):
        mentor = f"IT_Variance_{uuid.uuid4().hex[:6]}"
        detail = _upload_and_commit(admin_client, new_program["id"], mentor)
        recap = next(s for s in detail["sessions"] if s["topic"] == "Added recap")

        r = admin_client.put(f"/api/sessions/{recap['id']}", json={"planned_date": "2031-03-11"})
        assert r.json()["variance_days"] == 1
        r = admin_client.put(f"/api/sessions/{recap['id']}", json={"planned_date": ""})
        assert r.json()["planned_date"] is None and r.json()["variance_days"] is None

    def test_cancelled_sessions_are_left_out(self, admin_client, new_program):
        mentor = f"IT_Variance_{uuid.uuid4().hex[:6]}"
        detail = _upload_and_commit(admin_client, new_program["id"], mentor)
        late = next(s for s in detail["sessions"] if s["topic"] == "Module 2")
        r = admin_client.patch(f"/api/sessions/{late['id']}/status", json={"status": "cancelled"})
        assert r.json()["variance_days"] == 5
        v = admin_client.get(f"/api/programs/{new_program['id']}").json()["variance"]
        assert v["delayed"] == 0 and v["tracked"] == 1

    def test_program_list_carries_the_summary(self, admin_client, new_program):
        mentor = f"IT_Variance_{uuid.uuid4().hex[:6]}"
        _upload_and_commit(admin_client, new_program["id"], mentor)
        listed = next(p for p in admin_client.get("/api/programs").json() if p["id"] == new_program["id"])
        assert listed["variance"]["end_slip_days"] == 7

    def test_manual_session_with_planned_date(self, admin_client, new_program):
        r = admin_client.post("/api/sessions", json={
            "program_id": new_program["id"], "date": "2031-04-02", "planned_date": "2031-04-01",
            "start_time": "10:00", "end_time": "12:00", "topic": "Manual",
            "mentor_name": f"IT_Variance_{uuid.uuid4().hex[:6]}"})
        assert r.status_code == 200, r.text
        assert r.json()["variance_days"] == 1
