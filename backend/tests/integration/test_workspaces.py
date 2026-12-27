"""Who sees what, attendance tied to the schedule, the team member workspace and the
administrator's monthly page."""
import io
import json
from datetime import date, timedelta
from urllib.parse import unquote

import openpyxl
import pytest

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
TODAY = date.today()


def day(n):
    return (TODAY + timedelta(days=n)).isoformat()


def tracker(*names):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Consolidated Report"
    ws["A1"], ws["B1"] = "S.No", "Name"
    for i, n in enumerate(names or ("Learner One", "Learner Two"), start=1):
        ws.cell(i + 2, 1, i)
        ws.cell(i + 2, 2, n)
    wb.create_sheet("Overall Attendance %")["B1"] = "Name"
    wb.create_sheet("Login")
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def teams(*names, minutes=60):
    rows = "".join(f"{n},1/13/27 10:00 AM,1/13/27 11:00 AM,{minutes}m,\n" for n in names or ("Learner One",))
    return ("Summary\nMeeting Start Time,1/13/27, 10:00:00 AM\nMeeting Duration,60m\n\n3. In-Meeting Activities\n"
            "Name,First Join,Last Leave,In-Meeting Duration,Attentiveness\n" + rows).encode("utf-16")


def rows_of(user, program):
    r = user.get(f"/api/programs/{program['id']}")
    assert r.status_code == 200, r.text
    return r.json()["sessions"]


def ref(d, topic):
    import delivery_status
    return delivery_status.session_ref(d, topic)


def take(user, program, name, d, schedule_ref="", replace="", tr=None, who=(), **data):
    return user.post("/api/attendance/update",
                     files={"tracker": ("t.xlsx", tr or tracker(), XLSX), "teams": ("a.csv", teams(*who), "text/csv")},
                     data={"program_id": program["id"], "session_name": name, "session_date": d,
                           "schedule_ref": schedule_ref, "replace": replace, **data})


def info(r):
    assert r.status_code == 200, r.text
    return json.loads(unquote(r.headers["x-process-info"]))


def sessions_of(user, program):
    r = user.get(f"/api/programs/{program['id']}/attendance-sessions")
    assert r.status_code == 200, r.text
    return {s["module"]: s for s in r.json()["sessions"]}


def overview_row(admin, program, d=None):
    d = date.fromisoformat(d) if d else TODAY
    r = admin.get("/api/overview", params={"month": d.month, "year": d.year})
    assert r.status_code == 200, r.text
    return next((p for p in r.json()["programs"] if p["id"] == program["id"]), None)


@pytest.fixture()
def reminders_on(monkeypatch):
    monkeypatch.setenv("REMINDERS_START_DATE", day(-400))


class TestOwnership:
    def test_creator_owns_it_and_others_are_kept_out(self, asha, ben, make_program):
        p = make_program(asha, [(day(0), "Module 1")])
        assert p["owner_id"] == asha.id and p["owner_name"] == "Asha" and p["attendance_threshold"] == 50
        assert p["id"] in {x["id"] for x in asha.get("/api/programs").json()}
        assert p["id"] not in {x["id"] for x in ben.get("/api/programs").json()}
        for path in (f"/api/programs/{p['id']}", f"/api/programs/{p['id']}/attendance-sessions"):
            assert ben.get(path).status_code == 403
        assert take(ben, p, "Module 1", day(0)).status_code == 403
        assert ben.put(f"/api/programs/{p['id']}/threshold", json={"attendance_threshold": 1}).status_code == 403
        assert ben.post(f"/api/programs/{p['id']}/attendance-not-needed",
                        json={"ref": ref(day(0), "Module 1"), "reason": "x"}).status_code == 403

    def test_handing_over_moves_access(self, admin_client, asha, ben, make_program):
        p = make_program(asha)
        url = f"/api/programs/{p['id']}/owner"
        assert asha.put(url, json={"owner_id": ben.id}).status_code == 403
        r = admin_client.put(url, json={"owner_id": ben.id})
        assert r.status_code == 200 and r.json()["owner_name"] == "Ben" and r.json()["team_member"] == "Ben"
        assert asha.get(f"/api/programs/{p['id']}").status_code == 403
        assert ben.get(f"/api/programs/{p['id']}").status_code == 200
        r = admin_client.put(url, json={"owner_id": ben.id, "backup_id": asha.id})
        assert r.json()["backup_name"] == "Asha"
        assert asha.get(f"/api/programs/{p['id']}").status_code == 200
        row = next(x for x in asha.get("/api/workspace").json()["programs"] if x["id"] == p["id"])
        assert row["covering_for"] == "Ben"

    def test_owner_has_to_be_a_real_team_account(self, admin_client, asha, viewer, make_program):
        url = f"/api/programs/{make_program(asha)['id']}/owner"
        for body in ({"owner_id": viewer.id}, {"owner_id": "nobody"}, {"owner_id": None},
                     {"owner_id": asha.id, "backup_id": asha.id}):
            r = admin_client.put(url, json=body)
            assert r.status_code == 400 and isinstance(r.json()["detail"], str), body

    def test_team_member_cannot_assign_through_the_program_form(self, asha, ben, make_program):
        p = make_program(asha, owner_id=ben.id)
        assert p["owner_id"] == asha.id
        r = asha.put(f"/api/programs/{p['id']}", json={"name": "New", "client": "C", "project_code": "PC", "team_member": "T", "owner_id": ben.id, "mentors": []})
        assert r.status_code == 200, r.text
        assert asha.get(f"/api/programs/{p['id']}").json()["owner_id"] == asha.id

    def test_cut_off_is_kept_and_checked(self, asha, make_program):
        p = make_program(asha, [(day(-1), "Module 1")], attendance_threshold=80)
        assert asha.put(f"/api/programs/{p['id']}", json={"name": "New", "client": "C", "project_code": "PC", "team_member": "T", "mentors": []}).status_code == 200
        assert asha.get(f"/api/programs/{p['id']}").json()["attendance_threshold"] == 80
        r = asha.put(f"/api/programs/{p['id']}/threshold", json={"attendance_threshold": 101})
        assert r.status_code == 400 and isinstance(r.json()["detail"], str)
        assert asha.put(f"/api/programs/{p['id']}/threshold", json={"attendance_threshold": 90}).status_code == 200
        # no threshold sent: the program's 90% applies, and 50 of 60 minutes isn't enough
        r = asha.post("/api/attendance/update", files={
            "tracker": ("t.xlsx", tracker(), XLSX), "teams": ("a.csv", teams("Learner One", minutes=50), "text/csv")},
            data={"program_id": p["id"], "session_name": "Module 1", "session_date": day(-1)})
        assert info(r)["present"] == 0


class TestTeamMembersSeeTheirOwn:
    def test_dashboard_and_schedule_changes(self, admin_client, asha, ben, make_program):
        p = make_program(asha, [(day(0), "Module 1")])
        sid = rows_of(asha, p)[0]["id"]
        asha.put(f"/api/sessions/{sid}", json={"date": day(1)})
        for who, seen in ((asha, True), (ben, False), (admin_client, True)):
            d = who.get("/api/dashboard").json()
            assert (p["name"] in json.dumps(d)) is seen
            assert (p["id"] in json.dumps(who.get("/api/schedule-changes/recent").json())) is seen
        d = ben.get("/api/dashboard").json()
        assert {x["id"] for x in d["programs"]} == {x["id"] for x in ben.get("/api/programs").json()}
        assert {x["program_id"] for x in d["sessions"]} <= {x["id"] for x in d["programs"]}

    def test_meta_lists_all_but_marks_mine(self, asha, ben, make_program):
        p = make_program(asha)
        for who, mine in ((asha, True), (ben, False)):
            assert next(x for x in who.get("/api/meta").json()["programs"] if x["id"] == p["id"])["mine"] is mine

    def test_sow(self, asha, ben, make_program):
        p = make_program(asha, [("2031-03-04", "Module 1", "Mentor Sow31")])
        q = {"month": "3", "year": 2031}
        assert "Mentor Sow31" in json.dumps(asha.get("/api/sow", params=q).json()["grouped"])
        assert ben.get("/api/sow", params=q).json()["grouped"] == []
        assert ben.get("/api/sow", params={**q, "programs": p["id"]}).json()["grouped"] == []
        assert asha.get("/api/sow/download", params=q).status_code == 200
        assert len([h for h in asha.get("/api/sow/history").json()["history"] if h["year"] == 2031]) == 1
        assert [h for h in ben.get("/api/sow/history").json()["history"] if h["year"] == 2031] == []

    def test_filtered_sow_does_not_call_other_programs_removed(self, admin_client, asha, make_program):
        a = make_program(asha, [("2031-04-04", "Module 1", "Mentor Sow41")])
        make_program(asha, [("2031-04-05", "Module 1", "Mentor Sow42")])
        q = {"month": "4", "year": 2031}
        admin_client.get("/api/sow/download", params=q)
        assert admin_client.get("/api/sow", params={**q, "programs": a["id"]}).json()["changes"] == []

    def test_viewers_are_refused(self, viewer):
        for path in ("/api/workspace", "/api/workspace/count", "/api/notes"):
            assert viewer.get(path).status_code == 403

    def test_administrator_pages_are_closed_to_team_members(self, asha):
        q = {"month": 1, "year": 2027}
        assert asha.get("/api/overview", params=q).status_code == 403
        assert asha.get("/api/overview/export", params=q).status_code == 403
        assert asha.get("/api/mentor-review").status_code == 403
        assert asha.post("/api/mentor-review", json={"session_ids": ["x"], "action": "keep"}).status_code == 403
        assert asha.post("/api/session-decisions", json={"items": [], "decision": "count"}).status_code == 403


class TestBlankMentors:
    def _upload(self, user, program, headers, rows):
        """What the app does: read the file, then save the rows that don't clash."""
        r = user.post(f"/api/programs/{program['id']}/schedule", files=self._schedule(headers, rows))
        assert r.status_code == 200 and r.json()["conflicts"] == [], r.text
        r = user.post(f"/api/programs/{program['id']}/sessions/bulk", json={"sessions": r.json()["clean"]})
        assert r.status_code == 200, r.text

    def _schedule(self, headers, rows):
        wb = openpyxl.Workbook()
        wb.active.append(headers)
        for r in rows:
            wb.active.append(r)
        buf = io.BytesIO()
        wb.save(buf)
        return {"file": ("s.xlsx", buf.getvalue(), XLSX)}

    def test_blank_stays_blank_and_off_the_sow(self, asha, make_program):
        p = make_program(asha)
        mentor = f"Known {p['id'][:6]}"
        self._upload(
            asha, p, ["Date", "Start Time", "End Time", "Topic", "Mentor"],
            [["2031-05-05", "10:00", "11:00", "Module 1", mentor], ["2031-05-06", "10:00", "11:00", "Module 2", None],
             ["2031-05-07", "10:00", "11:00", "Monthly Reserve Slot", None]])
        got = {s["topic"]: s["mentor_name"] for s in rows_of(asha, p)}
        assert got == {"Module 1": mentor, "Module 2": "", "Monthly Reserve Slot": ""}
        sow = asha.get("/api/sow", params={"month": "5", "year": 2031, "programs": p["id"]}).json()
        assert [g["mentor"] for g in sow["grouped"]] == [mentor] and sow["grand_total"]["sessions"] == 1
        assert [x["module"] for x in sow["no_mentor"]] == ["Module 2"]

    def test_no_mentor_column_uses_the_only_mentor(self, asha, make_program):
        p = make_program(asha)
        self._upload(asha, p, ["Date", "Start Time", "End Time", "Topic"],
                     [["2031-06-05", "10:00", "11:00", "Module 1"], ["2031-06-06", "10:00", "11:00", "Kick-off"]])
        got = {s["topic"]: s["mentor_name"] for s in rows_of(asha, p)}
        assert got == {"Module 1": p["mentors"][0], "Kick-off": ""}

    def test_review_of_older_schedules(self, admin_client, asha, make_program, sync_sessions_col):
        p = make_program(asha)
        rows = [{"id": f"{p['id']}-{i}", "program_id": p["id"], "date": f"2031-07-0{i}", "start_time": "10:00",
                 "end_time": "11:00", "topic": t, "mentor_name": m, "status": "scheduled"}
                for i, (t, m) in enumerate([("Reserve Slot", p["mentors"][0]), ("Kick-off", p["mentors"][0]),
                                            ("Module 1", p["mentors"][0]), ("Reserve Slot", "Someone Else")], 1)]
        sync_sessions_col.insert_many(rows)

        def listed():
            return [s["id"] for s in admin_client.get("/api/mentor-review").json()["sessions"] if s["program_id"] == p["id"]]
        assert listed() == [rows[0]["id"], rows[1]["id"]]
        assert admin_client.post("/api/mentor-review", json={"session_ids": [rows[2]["id"]], "action": "clear"}).status_code == 400
        admin_client.post("/api/mentor-review", json={"session_ids": [rows[0]["id"]], "action": "clear"})
        admin_client.post("/api/mentor-review", json={"session_ids": [rows[1]["id"]], "action": "keep"})
        assert listed() == []
        got = {s["id"]: s["mentor_name"] for s in rows_of(asha, p)}
        assert got[rows[0]["id"]] == "" and got[rows[1]["id"]] == p["mentors"][0]


class TestAttendanceAgainstTheSchedule:
    def test_asks_before_replacing_then_leaves_one(self, asha, make_program):
        p = make_program(asha, [(day(-1), "Module 1")])
        key = ref(day(-1), "Module 1")
        first = take(asha, p, "typed differently", day(-1), key)
        assert list(sessions_of(asha, p)) == ["Module 1"]  # the schedule's name wins
        again = take(asha, p, "Module 1", day(-1), key, tr=first.content)
        assert again.status_code == 409 and "already saved" in again.json()["detail"]
        done = take(asha, p, "Module 1", day(-1), key, replace="1", tr=first.content, who=("Learner One", "Learner Two"))
        assert info(done)["replaced_record"] is True and info(done)["replaced_in_tracker"] is True
        s = sessions_of(asha, p)
        assert len(s) == 1 and s["Module 1"]["saved"]["present"] == 2 and s["Module 1"]["saved"]["saved_by"] == "Asha"

    def test_names_never_go_in_the_header(self, asha, make_program):
        p = make_program(asha, [(day(-1), "Module 1")])
        r = take(asha, p, "Module 1", day(-1))
        assert "learners" not in info(r) and "Learner One" not in unquote(r.headers["x-process-info"])

    def test_held_on_another_day_moves_the_session(self, admin_client, asha, make_program):
        p = make_program(asha, [(day(-3), "Module 1"), (day(-2), "Module 2")])
        assert take(asha, p, "Module 1", day(-2), ref(day(-3), "Module 1")).status_code == 200
        s = sessions_of(asha, p)
        assert (s["Module 1"]["date"], s["Module 1"]["state"], s["Module 2"]["state"]) == (day(-2), "recorded", "missing")
        changes = asha.get("/api/schedule-changes/recent").json()["changes"]
        assert any(c["program_id"] == p["id"] for c in changes)

    def test_will_not_move_onto_the_same_module(self, asha, make_program):
        p = make_program(asha, [(day(-3), "Module 1"), (day(-2), "Module 1")])
        r = take(asha, p, "Module 1", day(-2), ref(day(-3), "Module 1"))
        assert r.status_code == 400 and "already on the schedule" in r.json()["detail"]

    def test_a_failed_file_changes_nothing(self, asha, make_program):
        p = make_program(asha, [(day(-3), "Module 1")])
        r = asha.post("/api/attendance/update", files={"tracker": ("t.xlsx", b"broken", XLSX), "teams": ("a.csv", teams(), "text/csv")},
                      data={"program_id": p["id"], "session_name": "Module 1", "session_date": day(-2),
                            "schedule_ref": ref(day(-3), "Module 1")})
        assert r.status_code == 400
        assert sessions_of(asha, p)["Module 1"]["date"] == day(-3)

    def test_unnamed_session_takes_the_name_given(self, asha, make_program):
        p = make_program(asha, [(day(-1), "New Session")])
        key = ref(day(-1), "New Session")
        assert take(asha, p, "", day(-1), key).status_code == 400
        assert take(asha, p, "Module 9", day(-1), key).status_code == 200
        assert [s["topic"] for s in rows_of(asha, p)] == ["Module 9"]
        assert sessions_of(asha, p)["Module 9"]["state"] == "recorded"

    def test_stale_choice_and_bad_date(self, asha, make_program):
        p = make_program(asha, [(day(-1), "Module 1")])
        r = take(asha, p, "Gone", day(-1), ref(day(-1), "Gone"))
        assert r.status_code == 400 and "Choose the session again" in r.json()["detail"]
        assert take(asha, p, "Module 1", "someday").status_code == 400

    def test_extra_session_is_kept_apart(self, admin_client, asha, make_program):
        p = make_program(asha, [(day(-1), "Module 1")])
        assert take(asha, p, "Doubt clearing", day(-1), "extra").status_code == 200
        s = sessions_of(asha, p)
        assert s["Module 1"]["state"] == "missing" and s["Doubt clearing"]["extra"] is True

    def _batch(self, user, p, rows):
        return user.post("/api/attendance/update-batch",
                         files=[("tracker", ("t.xlsx", tracker(), XLSX))] +
                               [("teams_files", (f"{i}.csv", teams(), "text/csv")) for i in range(len(rows))],
                         data={"program_id": p["id"], "session_names": [r[0] for r in rows],
                               "session_dates": [r[1] for r in rows], "schedule_refs": [r[2] for r in rows],
                               "replaces": ["" for _ in rows]})

    def test_batch(self, asha, make_program):
        p = make_program(asha, [(day(-3), "Module 1"), (day(-2), "Module 2")])
        one, two = ref(day(-3), "Module 1"), ref(day(-2), "Module 2")
        r = self._batch(asha, p, [("Module 1", day(-3), one), ("Module 1", day(-3), one)])
        assert r.status_code == 400 and "Two files" in r.json()["detail"]
        assert {s["state"] for s in sessions_of(asha, p).values()} == {"missing"}
        r = self._batch(asha, p, [("Module 2", day(-2), two), ("Module 1", day(-3), one)])
        assert r.status_code == 200, r.text
        assert "learners" not in unquote(r.headers["x-process-info"])
        assert {s["state"] for s in sessions_of(asha, p).values()} == {"recorded"}

    def test_nuveda_with_a_corrected_date(self, asha, make_program):
        from tests.integration.test_nuveda_routes import _files
        p = make_program(asha, [("2026-11-24", "Kickoff"), ("2026-11-25", "Deep Dive")])
        r = asha.post("/api/attendance/nuveda", files=_files(), data={
            "program_id": p["id"], "session_keys": ["2026-11-25T10:30"], "session_names": ["Deep Dive"],
            "session_dates": ["2026-11-26"], "schedule_refs": [ref("2026-11-25", "Deep Dive")]})
        assert r.status_code == 200, r.text
        s = sessions_of(asha, p)
        assert (s["Deep Dive"]["date"], s["Deep Dive"]["state"]) == ("2026-11-26", "recorded")

    def test_attendance_follows_a_renamed_or_moved_session(self, asha, make_program):
        p = make_program(asha, [(day(-4), "Module 1")])
        take(asha, p, "Module 1", day(-4))
        sid = rows_of(asha, p)[0]["id"]
        assert asha.put(f"/api/sessions/{sid}", json={"date": day(-2), "topic": "Module 1b"}).status_code == 200
        s = sessions_of(asha, p)
        assert list(s) == ["Module 1b"] and s["Module 1b"]["state"] == "recorded"


class TestWorkspace:
    def todos(self, user, p):
        return [t for t in user.get("/api/workspace").json()["todos"] if t["program_id"] == p["id"]]

    def test_quiet_until_the_start_date(self, asha, make_program, monkeypatch):
        monkeypatch.setenv("REMINDERS_START_DATE", day(30))
        p = make_program(asha, [(day(-5), "Module 1")])
        assert self.todos(asha, p) == []

    def test_attendance_todo_until_saved(self, asha, make_program, reminders_on):
        p = make_program(asha, [(day(-1), "Module 1"), (day(-2), "Module 2"), (day(0), "Module 3"), (day(1), "Reserve Slot")])
        att = [(t["module"], t["days"], t["late"]) for t in self.todos(asha, p) if t["kind"] == "attendance"]
        assert att == [("Module 2", 2, True), ("Module 1", 1, False)]
        take(asha, p, "Module 2", day(-2))
        assert [t["module"] for t in self.todos(asha, p) if t["kind"] == "attendance"] == ["Module 1"]
        assert asha.get("/api/workspace/count").json()["todo"] == len(asha.get("/api/workspace").json()["todos"])

    def test_not_needed(self, admin_client, asha, make_program, reminders_on):
        p = make_program(asha, [(day(-3), "Kick-off")])
        url, body = f"/api/programs/{p['id']}/attendance-not-needed", {"ref": ref(day(-3), "Kick-off")}
        assert [t["label"] for t in self.todos(asha, p) if t["kind"] == "attendance"] == ["Kick-off"]
        assert asha.post(url, json=body).status_code == 400  # a reason is required
        assert asha.post(url, json={**body, "reason": "Welcome call"}).status_code == 200
        assert [t for t in self.todos(asha, p) if t["kind"] == "attendance"] == []
        [s] = overview_row(admin_client, p, day(-3))["sessions"]
        assert s["bucket"] == "checking" and "Attendance not needed: Welcome call" in s["reasons"]
        assert asha.post(url, json={**body, "undo": True}).status_code == 200
        assert len([t for t in self.todos(asha, p) if t["kind"] == "attendance"]) == 1

    def test_schedule_gaps_look_a_week_ahead(self, asha, make_program, reminders_on):
        p = make_program(asha, [(day(3), "Module 1", ""), (day(4), "New Session"), (day(20), "Module 2", ""),
                                (day(2), "Kick-off", "")])
        assert [(t["date"], t["missing"]) for t in self.todos(asha, p) if t["kind"] == "gap"] == [
            (day(3), ["mentor"]), (day(4), ["module name"])]

    def test_sow_for_a_finished_month(self, asha, make_program, reminders_on):
        last = TODAY.replace(day=1) - timedelta(days=1)
        d = last.replace(day=10).isoformat()
        p = make_program(asha, [(d, "Module 1")])
        assert [t["state"] for t in self.todos(asha, p) if t["kind"] == "sow"] == ["not_done"]
        asha.get("/api/sow/download", params={"month": str(last.month), "year": last.year, "programs": p["id"]})
        assert [t for t in self.todos(asha, p) if t["kind"] == "sow"] == []
        asha.post("/api/sessions", json={"program_id": p["id"], "date": last.replace(day=11).isoformat(), "start_time": "10:00",
                                         "end_time": "11:00", "topic": "Module 2", "mentor_name": f"M Module 1 {p['project_code']}"})
        assert [t["state"] for t in self.todos(asha, p) if t["kind"] == "sow"] == ["changed"]


class TestNotes:
    def test_private_even_from_administrators(self, admin_client, asha, ben, make_program):
        p = make_program(asha)
        r = asha.post("/api/notes", json={"text": " Call the client ", "program_id": p["id"], "due_date": day(2)})
        assert r.status_code == 200 and r.json()["text"] == "Call the client"
        nid = r.json()["id"]
        for who in (ben, admin_client):
            assert nid not in json.dumps(who.get("/api/notes").json())
            assert who.put(f"/api/notes/{nid}", json={"text": "changed"}).status_code == 404
            assert who.delete(f"/api/notes/{nid}").status_code == 404
        assert ben.post("/api/notes", json={"text": "x", "program_id": p["id"]}).status_code == 400
        assert asha.put(f"/api/notes/{nid}", json={"done": True}).status_code == 200
        [n] = [n for n in asha.get("/api/notes").json()["notes"] if n["id"] == nid]
        assert n["done"] is True and n["text"] == "Call the client" and n["due_date"] == day(2)
        assert asha.delete(f"/api/notes/{nid}").status_code == 200

    def test_plain_messages_for_bad_input(self, asha):
        for body in ({"text": "  "}, {"text": "x" * 2001}, {"text": "x", "due_date": "soon"}):
            r = asha.post("/api/notes", json=body)
            assert r.status_code == 400 and isinstance(r.json()["detail"], str)

    def test_left_out_of_the_backup(self, admin_client, asha):
        import backup
        import inspect
        src = inspect.getsource(backup)
        assert "session_marks" in src and "notes_col" not in src


class TestMonthlyPage:
    M = {"month": 2, "year": 2032}

    def test_counts_and_decisions(self, admin_client, asha, make_program):
        p = make_program(asha, [("2032-02-03", "Module 1"), ("2032-02-04", "Kick-off"), ("2032-02-05", "Reserve Slot", "")])
        row = overview_row(admin_client, p, "2032-02-01")
        assert [row[k] for k in ("completed", "pending", "missing", "upcoming", "checking", "total")] == [0, 1, 0, 1, 2, 1]
        assert row["owner_name"] == "Asha"

        def decide(topic, d, decision):
            return admin_client.post("/api/session-decisions", json={
                "items": [{"program_id": p["id"], "ref": ref(d, topic)}], "decision": decision})
        assert decide("Kick-off", "2032-02-04", "count").json() == {"updated": 1}
        assert decide("Reserve Slot", "2032-02-05", "skip").status_code == 200
        row = overview_row(admin_client, p, "2032-02-01")
        assert (row["pending"], row["checking"], row["not_counted"], row["total"]) == (2, 0, 1, 2)
        assert decide("Kick-off", "2032-02-04", None).status_code == 200
        assert overview_row(admin_client, p, "2032-02-01")["checking"] == 1
        assert decide("Nope", "2032-02-04", "count").status_code == 404
        assert decide("Kick-off", "2032-02-04", "maybe").status_code == 400

    def test_a_decision_survives_a_new_schedule(self, admin_client, asha, make_program):
        p = make_program(asha, [("2032-02-04", "Kick-off")])
        admin_client.post("/api/session-decisions", json={
            "items": [{"program_id": p["id"], "ref": ref("2032-02-04", "Kick-off")}], "decision": "count"})
        sid = rows_of(asha, p)[0]["id"]
        asha.delete(f"/api/sessions/{sid}")
        asha.post("/api/sessions", json={"program_id": p["id"], "date": "2032-02-04", "start_time": "10:00",
                                         "end_time": "11:00", "topic": "Kick-Off", "mentor_name": ""})
        assert overview_row(admin_client, p, "2032-02-01")["total"] == 1

    def test_completed_after_attendance(self, admin_client, asha, make_program):
        p = make_program(asha, [(day(-1), "Module 1")])
        assert overview_row(admin_client, p, day(-1))["missing"] == 1
        take(asha, p, "Module 1", day(-1))
        row = overview_row(admin_client, p, day(-1))
        assert (row["completed"], row["missing"]) == (1, 0)

    def test_download(self, admin_client, asha, make_program):
        p = make_program(asha, [("2032-03-03", "Module 1")], name="Prögram / Ünicode", client="Ünit")
        r = admin_client.get("/api/overview/export", params={"month": 3, "year": 2032, "program_id": p["id"]})
        assert r.status_code == 200, r.text
        wb = openpyxl.load_workbook(io.BytesIO(r.content))
        assert wb.sheetnames[0] == "Session Count" and len(wb.sheetnames) == 2
        assert [c.value for c in wb["Session Count"][4]][1:] == ["Ünit", "Asha", "Prögram / Ünicode", 0, 1, 1, 0]
        assert admin_client.get("/api/overview/export", params={"month": 4, "year": 2032}).status_code == 400
        assert admin_client.get("/api/overview", params={"month": 13, "year": 2032}).status_code == 400
