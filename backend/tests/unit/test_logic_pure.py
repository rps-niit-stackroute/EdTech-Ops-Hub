"""Unit tests for logic.py's pure/sync helpers — health scoring color bands and
session-overlap detection. Async DB-backed functions (compute_health, check_availability,
SOW snapshot/history, Provision CRUD, etc.) need a Mongo test double and are out of
scope here."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import logic


class TestHealthColor:
    def test_green_at_and_above_75(self):
        assert logic.health_color(75) == "green"
        assert logic.health_color(100) == "green"

    def test_amber_between_50_and_75(self):
        assert logic.health_color(50) == "amber"
        assert logic.health_color(74.9) == "amber"

    def test_red_below_50(self):
        assert logic.health_color(0) == "red"
        assert logic.health_color(49.9) == "red"


class TestOverlap:
    def test_overlapping_ranges(self):
        assert logic._overlap(60, 120, 90, 150) is True

    def test_adjacent_ranges_do_not_overlap(self):
        # end of A == start of B is treated as non-overlapping (back-to-back sessions)
        assert logic._overlap(60, 120, 120, 180) is False

    def test_non_overlapping_ranges(self):
        assert logic._overlap(60, 120, 200, 260) is False

    def test_fully_contained_range_overlaps(self):
        assert logic._overlap(60, 180, 90, 120) is True


class TestEscape:
    def test_escapes_regex_special_characters(self):
        assert logic._escape("a.b*c") == r"a\.b\*c"

    def test_plain_alnum_unaffected(self):
        assert logic._escape("plaintext123") == "plaintext123"


class TestDefaultProvisionMentors:
    def test_is_a_non_empty_list_of_strings(self):
        assert isinstance(logic.DEFAULT_PROVISION_MENTORS, list)
        assert len(logic.DEFAULT_PROVISION_MENTORS) > 0
        assert all(isinstance(m, str) for m in logic.DEFAULT_PROVISION_MENTORS)


class TestSessionVarianceDays:
    def test_held_a_day_after_plan_is_plus_one(self):
        assert logic.session_variance_days({"date": "2026-12-18", "planned_date": "2026-12-17"}) == 1

    def test_on_plan_is_zero(self):
        assert logic.session_variance_days({"date": "2026-12-17", "planned_date": "2026-12-17"}) == 0

    def test_earlier_than_plan_is_negative(self):
        assert logic.session_variance_days({"date": "2026-12-15", "planned_date": "2026-12-17"}) == -2

    def test_crosses_month_and_year(self):
        assert logic.session_variance_days({"date": "2027-01-06", "planned_date": "2026-12-07"}) == 30

    def test_no_planned_date_is_none(self):
        assert logic.session_variance_days({"date": "2026-12-17"}) is None
        assert logic.session_variance_days({"date": "2026-12-17", "planned_date": None}) is None
        assert logic.session_variance_days({"date": "2026-12-17", "planned_date": "not a date"}) is None

    def test_moving_back_towards_plan_brings_variance_down(self):
        s = {"date": "2026-12-20", "planned_date": "2026-12-17"}
        assert logic.session_variance_days(s) == 3
        s["date"] = "2026-12-18"
        assert logic.session_variance_days(s) == 1


class TestVarianceSummary:
    def _s(self, date, planned=None, status=None):
        out = {"date": date}
        if planned:
            out["planned_date"] = planned
        if status:
            out["status"] = status
        return out

    def test_counts_and_delays(self):
        sessions = [
            self._s("2026-10-22", "2026-10-22"),                # on plan
            self._s("2026-12-01", "2026-11-17"),                # 14 late
            self._s("2026-12-07", "2026-11-26"),                # 11 late
            self._s("2026-11-10", "2026-11-12"),                # 2 early
            self._s("2026-11-17"),                              # added later, no plan
            self._s("2026-12-30", "2026-12-01", "cancelled"),   # cancelled: left out
        ]
        v = logic.variance_summary(sessions)
        assert v == {
            "sessions": 5, "tracked": 4, "untracked": 1,
            "on_plan": 1, "delayed": 2, "ahead": 1,
            "max_delay_days": 14, "avg_delay_days": 12.5,
            "end_slip_days": 11,   # last session 7 Dec vs last planned 26 Nov
        }

    def test_nothing_tracked(self):
        v = logic.variance_summary([self._s("2026-11-17")])
        assert v["tracked"] == 0 and v["end_slip_days"] is None
        assert v["max_delay_days"] == 0 and v["avg_delay_days"] == 0

    def test_end_slip_is_last_actual_minus_last_planned(self):
        # Planned to end 5 Jan; the 1 Jan session slipped to 10 Jan, so the program ends 5 days late.
        sessions = [self._s("2027-01-10", "2027-01-01"), self._s("2027-01-05", "2027-01-05")]
        assert logic.variance_summary(sessions)["end_slip_days"] == 5

    def test_sessions_added_after_the_plan_push_the_end_out(self):
        sessions = [self._s("2027-01-05", "2027-01-05"), self._s("2027-01-12")]
        assert logic.variance_summary(sessions)["end_slip_days"] == 7

    def test_finishing_early_is_negative(self):
        sessions = [self._s("2027-01-02", "2027-01-01"), self._s("2027-01-03", "2027-01-05")]
        assert logic.variance_summary(sessions)["end_slip_days"] == -2
