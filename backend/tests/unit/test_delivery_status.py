"""The rules behind the workspace, the administrator overview and the monthly count."""
from datetime import date

import pytest

import delivery_status as st

TODAY = date(2027, 1, 20)


def sess(day, topic="Module 1", mentor="M", pid="p", **kw):
    return {"id": f"{day}-{topic}-{mentor}", "program_id": pid, "date": day, "topic": topic, "mentor_name": mentor,
            "start_time": "10:00", "end_time": "12:00", **kw}


def rec(day, name="Module 1", pid="p", at="2027-01-01", **kw):
    return {"id": f"{day}-{name}-{at}", "program_id": pid, "date": day, "session_name": name, "created_at": at, **kw}


def mark(day, module, pid="p", **kw):
    return {"program_id": pid, "date": day, "module_key": st.module_key(module), **kw}


def run(sessions, records=(), marks=()):
    return [st.assess(o, TODAY) for o in st.link(st.occurrences(sessions), records, marks)]


class TestModuleKey:
    def test_ignores_case_spacing_and_punctuation(self):
        assert st.module_key(" Module 1 -  Intro\u200b ") == st.module_key("module 1: intro")

    def test_keeps_languages_apart(self):
        assert len({st.module_key(x) for x in ("C", "C++", "C#")}) == 3


class TestLabels:
    @pytest.mark.parametrize("topic,label", [
        ("Monthly Reserve Slot", "Reserve slot"), ("Buffer day", "Reserve slot"), ("Placeholder", "Reserve slot"),
        ("Acme Kickoff Session+Release of Self-study", "Kick-off"), ("Kick off session", "Kick-off"),
        ("Introspect 1 – Reflection", "Introspect"), ("Info Session", "Info session"),
        ("Buffer Overflow Attacks", None), ("Temporary Tables in SQL", None), ("Tools & Templates", None),
        ("Kick-starting DevOps", None), ("Case Study-3 (GROUP)", None), ("", None),
    ])
    def test_label(self, topic, label):
        assert st.activity_label(topic) == label


class TestOccurrences:
    def test_co_mentors_are_one_session(self):
        [o] = st.occurrences([sess("2027-01-13", mentor="A"), sess("2027-01-13", mentor="B")])
        assert o["mentors"] == ["A", "B"] and len(o["session_ids"]) == 2

    def test_two_modules_on_one_day_are_two_sessions(self):
        assert len(st.occurrences([sess("2027-01-13", "Module 1"), sess("2027-01-13", "Module 2")])) == 2

    def test_cancelled_and_unreadable_dates_are_left_out(self):
        assert st.occurrences([sess("2027-01-13", status="cancelled"), sess("soon")]) == []


class TestLinking:
    def test_latest_of_two_records_wins(self):
        [a] = run([sess("2027-01-13")], [rec("2027-01-13", at="2027-01-14", present=1),
                                         rec("2027-01-13", at="2027-01-15", present=9)])
        assert a["record"]["present"] == 9

    def test_older_hand_typed_name_is_taken_when_there_is_no_doubt(self):
        [a] = run([sess("2027-01-13", "Module 1: Security")], [rec("2027-01-13", "Security by design")])
        assert a["state"] == "recorded"

    def test_not_guessed_when_two_sessions_are_open_that_day(self):
        out = run([sess("2027-01-13", "Module 1"), sess("2027-01-13", "Module 2")], [rec("2027-01-13", "Security")])
        assert [(a["module"], a["state"], a["extra"]) for a in out if not a["extra"]] == [
            ("Module 1", "missing", False), ("Module 2", "missing", False)]
        assert [a["module"] for a in out if a["extra"]] == ["Security"]

    def test_said_to_be_off_schedule_is_never_matched_by_date(self):
        out = run([sess("2027-01-13")], [rec("2027-01-13", "Extra class", extra=True)])
        assert {a["module"]: a["bucket"] for a in out} == {"Module 1": "pending", "Extra class": "checking"}


class TestAssess:
    def bucket(self, *args, **kw):
        [a] = run(*args, **kw)
        return a["bucket"], a["state"]

    def test_completed_needs_the_date_to_have_passed_and_attendance(self):
        assert self.bucket([sess("2027-01-13")], [rec("2027-01-13")]) == ("completed", "recorded")
        assert self.bucket([sess("2027-01-13")]) == ("pending", "missing")
        assert self.bucket([sess("2027-01-20")]) == ("pending", "today")
        assert self.bucket([sess("2027-01-28")]) == ("pending", "upcoming")

    @pytest.mark.parametrize("kw,reason", [
        ({"topic": "Kick-off"}, "Kick-off"), ({"topic": ""}, "No module name"), ({"topic": "New Session"}, "No module name"),
        ({"mentor": ""}, "No mentor"), ({"topic": "Reserve Slot", "mentor": ""}, "Reserve slot"),
    ])
    def test_goes_to_checking_even_with_attendance(self, kw, reason):
        [a] = run([sess("2027-01-13", **kw)], [rec("2027-01-13", kw.get("topic", "Module 1"))])
        assert (a["bucket"], a["reasons"]) == ("checking", [reason])

    def test_an_administrators_decision_settles_it(self):
        s, r = [sess("2027-01-13", "Kick-off")], [rec("2027-01-13", "Kick-off")]
        assert self.bucket(s, r, [mark("2027-01-13", "Kick-off", decision="count")])[0] == "completed"
        assert self.bucket(s, r, [mark("2027-01-13", "Kick-off", decision="skip")])[0] == "not_counted"

    def test_skipping_attendance_cannot_complete_a_session_without_an_administrator(self):
        s, nn = [sess("2027-01-13")], {"not_needed": {"reason": "Self-study"}}
        assert self.bucket(s, (), [mark("2027-01-13", "Module 1", **nn)]) == ("checking", "not_needed")
        assert self.bucket(s, (), [mark("2027-01-13", "Module 1", decision="count", **nn)]) == ("completed", "not_needed")

    def test_attendance_taken_after_all_overrides_not_needed(self):
        m = [mark("2027-01-13", "Module 1", not_needed={"reason": "x"})]
        assert self.bucket([sess("2027-01-13")], [rec("2027-01-13")], m) == ("completed", "recorded")


class TestAttendanceDue:
    def due(self, s, marks=(), start=date(2027, 1, 1)):
        [a] = run([s], (), marks)
        return st.attendance_due(a, TODAY, start)

    def test_counts_days_from_the_day_after(self):
        assert self.due(sess("2027-01-19")) == 1
        assert self.due(sess("2027-01-20")) is None

    def test_quiet_before_the_start_date(self):
        assert self.due(sess("2026-12-30")) is None

    def test_quiet_for_reserve_slots_not_needed_and_ruled_out(self):
        assert self.due(sess("2027-01-13", "Reserve Slot")) is None
        assert self.due(sess("2027-01-13"), [mark("2027-01-13", "Module 1", not_needed={"reason": "x"})]) is None
        assert self.due(sess("2027-01-13"), [mark("2027-01-13", "Module 1", decision="skip")]) is None

    def test_kick_offs_are_reminded_until_someone_says_not_needed(self):
        assert self.due(sess("2027-01-13", "Kick-off")) == 7

    def test_start_date_can_be_set(self, monkeypatch):
        assert st.reminders_start() == date(2027, 1, 1)
        monkeypatch.setenv("REMINDERS_START_DATE", "2026-12-01")
        assert st.reminders_start() == date(2026, 12, 1)
        monkeypatch.setenv("REMINDERS_START_DATE", "nonsense")
        assert st.reminders_start() == date(2027, 1, 1)


def test_month_counts_add_up():
    n = st.month_counts(run(
        [sess("2027-01-05", "A"), sess("2027-01-06", "B"), sess("2027-01-28", "C"), sess("2027-01-07", "Kick-off"),
         sess("2027-01-08", "Reserve Slot", mentor="")],
        [rec("2027-01-05", "A")], [mark("2027-01-08", "Reserve Slot", decision="skip")]))
    assert n == {"completed": 1, "pending": 2, "missing": 1, "upcoming": 1, "checking": 1, "not_counted": 1, "total": 3}


class TestSow:
    SNAP = {"A": {"sessions_conducted": 2, "total_hours": 4.0}}

    @pytest.mark.parametrize("rows,snaps,over,state", [
        ({}, {}, True, "none"),
        ({"A": (2, 4.0)}, {}, False, "not_due"),
        ({"A": (2, 4.0)}, {}, True, "not_done"),
        ({"A": (2, 4.0)}, SNAP, True, "done"),
        ({"A": (3, 6.0)}, SNAP, True, "changed"),
        ({}, SNAP, True, "changed"),
        ({"A": (2, 4.0), "B": (1, 2.0)}, SNAP, True, "partial"),
    ])
    def test_state(self, rows, snaps, over, state):
        assert st.sow_state(rows, snaps, over) == state

    def test_months_since_crosses_the_year(self):
        assert st.months_since(date(2026, 11, 1), date(2027, 2, 3)) == [(11, 2026), (12, 2026), (1, 2027), (2, 2027)]
