"""Unit tests for schedule_parser.py — Excel schedule -> session list."""
import io
import sys
from pathlib import Path

import openpyxl
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from schedule_parser import (
    _cell_str, _find_header_row, _find_col, _find_columns, _find_date_col, _cell,
    _row_has_date, _header_block, _merged_header,
    _parse_start_end, _parse_duration, _parse_mentors, parse_schedule,
)


def _wb_bytes(rows):
    wb = openpyxl.Workbook()
    ws = wb.active
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


class TestCellStr:
    def test_none_becomes_empty(self):
        assert _cell_str(None) == ""

    def test_strips_whitespace(self):
        assert _cell_str("  hello  ") == "hello"

    def test_non_string_stringified(self):
        assert _cell_str(42) == "42"


class TestFindHeaderRow:
    def test_finds_row_with_date_and_topic(self):
        rows = [
            ["Program Schedule"],
            ["Date", "Start Time", "End Time", "Topic", "Mentor"],
            ["2026-05-22", "10:00", "11:00", "Intro", "John"],
        ]
        assert _find_header_row(rows) == 1

    def test_defaults_to_zero_when_not_found(self):
        rows = [["a", "b"], ["c", "d"]]
        assert _find_header_row(rows) == 0

    def test_only_scans_first_15_rows(self):
        rows = [["filler"] for _ in range(20)]
        rows[16] = ["Date", "Session Time"]
        assert _find_header_row(rows) == 0

    def test_bare_day_header_counts_as_date_like(self):
        # Some templates label the date column "Day" instead of "Date".
        rows = [["Sl No", "Module"], ["", "", "Day", "Time"], ["1", "2026-05-22", "10:00"]]
        assert _find_header_row(rows) == 1

    def test_day_of_week_column_does_not_count_as_date_like(self):
        # "day" must match a whole cell, not any header containing the substring
        # — a "Day of Week" column alongside a real Date column must not confuse
        # the detector into stopping one row early.
        rows = [["Day of Week", "Duration"], ["Date", "Topic"], ["2026-05-22", "Intro"]]
        assert _find_header_row(rows) == 1


class TestRowHasDate:
    def test_true_when_any_cell_parses_as_a_date(self):
        assert _row_has_date(["Reserve Slot", "", "2026-05-22", ""]) is True

    def test_false_for_label_only_row(self):
        assert _row_has_date(["VILT", "Day", "Time", "Mentor"]) is False

    def test_false_for_none_or_empty_row(self):
        assert _row_has_date(None) is False
        assert _row_has_date([]) is False


class TestHeaderBlock:
    def test_expands_backward_into_a_non_data_label_row(self):
        # "Module" sits one row above the "Day/Time/Mentor" sub-header it belongs to.
        rows = [
            ["Sl No", "Phase", "Topic", "Module", None, None, None],
            ["", "", "", "", "VILT", "Day", "Time", "Mentor"],
            ["0", "", "", "Kickoff", "1", "2026-09-04", "TBC", "Team"],
        ]
        assert _header_block(rows, 1) == (0, 2)

    def test_does_not_expand_into_the_first_data_row(self):
        rows = [
            ["Date", "Start Time", "End Time", "Topic", "Mentor"],
            ["2026-05-22", "10:00 AM", "11:30 AM", "Intro", "John"],
        ]
        assert _header_block(rows, 0) == (0, 1)

    def test_expands_backward_into_a_title_row_when_that_row_has_no_date(self):
        # This is expected and harmless on its own — _merged_header (tested
        # below) is what keeps a title row's text from clobbering the real
        # header, since the anchor row's own values always win.
        rows = [
            ["Program: XYZ Batch 1"],
            ["Date", "Start Time", "End Time", "Topic", "Mentor"],
            ["2026-05-22", "10:00 AM", "11:30 AM", "Intro", "John"],
        ]
        assert _header_block(rows, 1) == (0, 2)


class TestMergedHeader:
    def test_split_header_columns_all_get_filled_in(self):
        rows = [
            ["Sl No", "Phase", "Topic", "Module", None, None, None, None],
            ["", "", "", "", "VILT", "Day", "Day", "Time", "Mentor"],
        ]
        header = _merged_header(rows, 1, 0, 2)
        assert header == ["sl no", "phase", "topic", "module", "vilt", "day", "day", "time", "mentor"]

    def test_anchor_row_values_are_never_overwritten_by_a_neighbour(self):
        # A title row above a normal, fully-populated header must not leak its
        # text into any column — the anchor (the real header row) always wins.
        rows = [
            ["Program: XYZ Batch 1 Full Schedule"],
            ["Date", "Start Time", "End Time", "Topic", "Mentor"],
        ]
        header = _merged_header(rows, 1, 0, 2)
        assert header == ["date", "start time", "end time", "topic", "mentor"]

    def test_single_row_block_returns_that_row_unchanged(self):
        rows = [["Date", "Topic"]]
        assert _merged_header(rows, 0, 0, 1) == ["date", "topic"]


class TestFindDateCol:
    def test_prefers_a_literal_date_column(self):
        assert _find_date_col(["day", "date"]) == 1

    def test_falls_back_to_bare_day_column(self):
        assert _find_date_col(["sl no", "day", "time"]) == 1

    def test_day_of_week_is_not_mistaken_for_the_date_column(self):
        assert _find_date_col(["day of week", "topic"]) is None


class TestFindCol:
    def test_finds_matching_column(self):
        header = ["date", "start time", "end time"]
        assert _find_col(header, "start") == 1

    def test_returns_none_when_absent(self):
        header = ["date", "topic"]
        assert _find_col(header, "mentor") is None

    def test_multiple_keys_first_match_wins(self):
        header = ["module", "date"]
        assert _find_col(header, "topic", "module") == 0


class TestFindColumns:
    def test_identifies_all_columns_and_multiple_mentor_cols(self):
        header = ["date", "start time", "end time", "topic", "duration", "mentor 1", "trainer"]
        cols = _find_columns(header)
        assert cols["date"] == 0
        assert cols["start"] == 1
        assert cols["end"] == 2
        assert cols["topic"] == 3
        assert cols["duration"] == 4
        assert cols["mentor_cols"] == [5, 6]

    def test_missing_columns_are_none(self):
        header = ["date"]
        cols = _find_columns(header)
        assert cols["start"] is None
        assert cols["mentor_cols"] == []


class TestCell:
    def test_none_col_returns_none(self):
        assert _cell(["a", "b"], None) is None

    def test_out_of_range_returns_none(self):
        assert _cell(["a"], 5) is None

    def test_valid_index(self):
        assert _cell(["a", "b"], 1) == "b"


class TestParseStartEnd:
    def test_separate_start_end_columns(self):
        cols = {"start": 0, "end": 1, "time": None}
        assert _parse_start_end(["10:00 AM", "11:30 AM"], cols) == ("10:00", "11:30")

    def test_combined_time_range_column(self):
        cols = {"start": None, "end": None, "time": 0}
        assert _parse_start_end(["10:00 AM - 11:30 AM"], cols) == ("10:00", "11:30")

    def test_range_with_en_dash(self):
        cols = {"start": None, "end": None, "time": 0}
        assert _parse_start_end(["10:00 AM – 11:30 AM"], cols) == ("10:00", "11:30")

    def test_range_with_to_separator(self):
        cols = {"start": None, "end": None, "time": 0}
        assert _parse_start_end(["10:00 AM to 11:30 AM"], cols) == ("10:00", "11:30")

    def test_completely_unparseable_defaults_to_midnight(self):
        cols = {"start": None, "end": None, "time": None}
        assert _parse_start_end([], cols) == ("00:00", "00:00")

    def test_end_falls_back_to_start_when_only_start_found(self):
        cols = {"start": 0, "end": 1, "time": None}
        assert _parse_start_end(["10:00 AM", None], cols) == ("10:00", "10:00")


class TestParseDuration:
    def test_none_col_returns_none(self):
        cols = {"duration": None}
        assert _parse_duration(["x"], cols) is None

    def test_blank_value_returns_none(self):
        cols = {"duration": 0}
        assert _parse_duration(["   "], cols) is None

    def test_numeric_value_rounds_to_2dp(self):
        cols = {"duration": 0}
        assert _parse_duration([1.5], cols) == 1.5
        assert _parse_duration([2], cols) == 2.0

    def test_plain_numeric_string_is_hours(self):
        cols = {"duration": 0}
        assert _parse_duration(["1.5"], cols) == 1.5

    def test_token_duration_string_converted_to_hours(self):
        cols = {"duration": 0}
        assert _parse_duration(["1h 30m"], cols) == 1.5


class TestParseMentors:
    def test_single_mentor(self):
        cols = {"mentor_cols": [0]}
        assert _parse_mentors(["John Doe"], cols) == ["John Doe"]

    def test_comma_and_slash_separated_multi_mentor(self):
        cols = {"mentor_cols": [0]}
        assert _parse_mentors(["John Doe, Jane Roe/Bob Smith"], cols) == ["John Doe", "Jane Roe", "Bob Smith"]

    def test_multiple_mentor_columns_combined(self):
        cols = {"mentor_cols": [0, 1]}
        assert _parse_mentors(["John", "Jane"], cols) == ["John", "Jane"]

    def test_no_mentor_columns_returns_blank_placeholder(self):
        cols = {"mentor_cols": []}
        assert _parse_mentors(["x"], cols) == [""]

    def test_empty_cells_skipped(self):
        cols = {"mentor_cols": [0, 1]}
        assert _parse_mentors(["", "Jane"], cols) == ["Jane"]


class TestParseSchedule:
    def test_empty_workbook_returns_empty_list(self):
        wb = openpyxl.Workbook()
        buf = io.BytesIO()
        wb.save(buf)
        assert parse_schedule(buf.getvalue()) == []

    def test_basic_schedule_single_mentor(self):
        rows = [
            ["Date", "Start Time", "End Time", "Topic", "Mentor"],
            ["2026-05-22", "10:00 AM", "11:30 AM", "Intro to Testing", "John Doe"],
        ]
        sessions = parse_schedule(_wb_bytes(rows))
        assert len(sessions) == 1
        s = sessions[0]
        assert s["date"] == "2026-05-22"
        assert s["start_time"] == "10:00"
        assert s["end_time"] == "11:30"
        assert s["topic"] == "Intro to Testing"
        assert s["mentor_name"] == "John Doe"

    def test_multi_mentor_row_expands_to_multiple_sessions(self):
        rows = [
            ["Date", "Start Time", "End Time", "Topic", "Mentor"],
            ["2026-05-22", "10:00 AM", "11:30 AM", "Pairing", "John Doe, Jane Roe"],
        ]
        sessions = parse_schedule(_wb_bytes(rows))
        assert len(sessions) == 2
        assert {s["mentor_name"] for s in sessions} == {"John Doe", "Jane Roe"}

    def test_rows_with_unparseable_date_are_skipped(self):
        rows = [
            ["Date", "Start Time", "End Time", "Topic", "Mentor"],
            ["not a date", "10:00 AM", "11:30 AM", "Intro", "John"],
            ["2026-05-23", "10:00 AM", "11:30 AM", "Intro 2", "John"],
        ]
        sessions = parse_schedule(_wb_bytes(rows))
        assert len(sessions) == 1
        assert sessions[0]["date"] == "2026-05-23"

    def test_none_rows_skipped(self):
        # openpyxl can yield an all-None row for a fully blank row within range.
        rows = [
            ["Date", "Start Time", "End Time", "Topic", "Mentor"],
            [None, None, None, None, None],
            ["2026-05-23", "10:00 AM", "11:30 AM", "Intro", "John"],
        ]
        sessions = parse_schedule(_wb_bytes(rows))
        assert len(sessions) == 1

    def test_combined_time_range_column_schedule(self):
        rows = [
            ["Date", "Session Time", "Topic", "Trainer"],
            ["2026-05-22", "10:00 AM - 11:30 AM", "Intro", "John"],
        ]
        sessions = parse_schedule(_wb_bytes(rows))
        assert len(sessions) == 1
        assert sessions[0]["start_time"] == "10:00"
        assert sessions[0]["end_time"] == "11:30"

    def test_duration_column_parsed(self):
        rows = [
            ["Date", "Start Time", "End Time", "Topic", "Mentor", "Duration (hrs)"],
            ["2026-05-22", "10:00 AM", "11:30 AM", "Intro", "John", "1.5"],
        ]
        sessions = parse_schedule(_wb_bytes(rows))
        assert sessions[0]["duration"] == 1.5

    def test_two_row_split_header_with_bare_day_column(self):
        # Reproduces the real "CTS Advanced AI-Enabled SRE Schedule" template:
        # Sl No/Phase/Topic/Module on one row, VILT/Day/Day/Time/Mentor on the
        # next — this used to parse zero sessions because no single row had
        # both a date-like column and a topic-like column, and the date column
        # is labelled "Day" rather than "Date".
        rows = [
            ["Sl No", "Phase", "Topic", "Module", None, None, None, None],
            ["", "", "", "", "VILT", "Day", "Day", "Time", "Mentor"],
            ["0", "", "", "Program kick-off", "1", "2026-09-04", "2026-09-04", "TBC", "CTS+NIIT Team"],
            ["1", "Phase 1", "SRE Core", "SRE foundations", "3", "2026-09-07", "2026-09-07",
             "9:00 AM to 12:00 PM IST", "Ashish"],
        ]
        sessions = parse_schedule(_wb_bytes(rows))
        assert len(sessions) == 2
        assert sessions[0]["date"] == "2026-09-04"
        assert sessions[0]["mentor_name"] == "CTS+NIIT Team"
        assert sessions[1]["date"] == "2026-09-07"
        assert sessions[1]["start_time"] == "09:00"
        assert sessions[1]["end_time"] == "12:00"
        assert sessions[1]["topic"] == "SRE Core"
        assert sessions[1]["mentor_name"] == "Ashish"

    def test_title_row_above_a_normal_single_row_header_still_works(self):
        # Regression guard: a title/metadata row directly above an otherwise
        # complete header must not have its text leak into any column — the
        # header row's own (fully populated) values must win outright.
        rows = [
            ["Program: XYZ Batch 1 Full Schedule"],
            ["Date", "Start Time", "End Time", "Topic", "Mentor"],
            ["2026-05-22", "10:00 AM", "11:30 AM", "Intro", "John"],
        ]
        sessions = parse_schedule(_wb_bytes(rows))
        assert len(sessions) == 1
        assert sessions[0]["date"] == "2026-05-22"
        assert sessions[0]["topic"] == "Intro"
        assert sessions[0]["mentor_name"] == "John"


HEADER = ["Date", "Start Time", "End Time", "Topic", "Mentor"]


def _multi_tab_bytes(tabs, active):
    """tabs: list of (title, rows). active: title of the tab that was open when saved."""
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for title, rows in tabs:
        ws = wb.create_sheet(title)
        for r in rows:
            ws.append(r)
    wb.active = wb.sheetnames.index(active)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _row(topic, date="2027-01-12"):
    return [date, "6:00 PM", "8:00 PM", topic, "Rahul Mehta"]


class TestSheetSelection:
    """The upload template has 'Schedule', 'How to fill' and 'Example' tabs; the parser
    used to read only whichever tab was open when the file was saved."""

    TEMPLATE = [
        ("Schedule", [HEADER, _row("Real session")]),
        ("How to fill", [["Fill the Schedule tab"], ["Date", "Start Time and End Time must be real dates"]]),
        ("Example", [HEADER, _row("Example session")]),
    ]

    def test_open_schedule_tab_is_read(self):
        sessions = parse_schedule(_multi_tab_bytes(self.TEMPLATE, "Schedule"))
        assert [s["topic"] for s in sessions] == ["Real session"]

    def test_saved_on_instructions_tab_still_reads_schedule_tab(self):
        sessions = parse_schedule(_multi_tab_bytes(self.TEMPLATE, "How to fill"))
        assert [s["topic"] for s in sessions] == ["Real session"]

    def test_saved_on_example_tab_reads_schedule_not_example(self):
        sessions = parse_schedule(_multi_tab_bytes(self.TEMPLATE, "Example"))
        assert [s["topic"] for s in sessions] == ["Real session"]

    def test_empty_schedule_tab_never_falls_back_to_example(self):
        tabs = [("Schedule", [HEADER]), self.TEMPLATE[1], self.TEMPLATE[2]]
        assert parse_schedule(_multi_tab_bytes(tabs, "Example")) == []
        assert parse_schedule(_multi_tab_bytes(tabs, "How to fill")) == []

    def test_schedule_tab_name_is_case_and_space_insensitive(self):
        tabs = [(" schedule ", [HEADER, _row("Real session")]), ("Notes", [["nothing here"]])]
        sessions = parse_schedule(_multi_tab_bytes(tabs, "Notes"))
        assert [s["topic"] for s in sessions] == ["Real session"]

    def test_open_tab_with_sessions_wins_over_a_schedule_tab(self):
        tabs = [("Schedule", [HEADER, _row("Old copy")]), ("Batch 2", [HEADER, _row("Batch 2 session")])]
        sessions = parse_schedule(_multi_tab_bytes(tabs, "Batch 2"))
        assert [s["topic"] for s in sessions] == ["Batch 2 session"]

    def test_master_calendar_never_borrows_another_programs_tab(self):
        # One tab per program and no 'Schedule' tab: an empty open tab stays empty
        # rather than silently importing some other program's sessions.
        tabs = [("SOW", [["Month", "Client", "Total Hours"]]),
                ("Program A", [HEADER, _row("Program A session")]),
                ("Program B", [HEADER, _row("Program B session")])]
        assert parse_schedule(_multi_tab_bytes(tabs, "SOW")) == []
        assert [s["topic"] for s in parse_schedule(_multi_tab_bytes(tabs, "Program B"))] == ["Program B session"]

    def test_lone_example_style_tab_is_still_read(self):
        # A file whose only tab happens to be called 'Sample schedule' behaves as before.
        tabs = [("Sample schedule", [HEADER, _row("Only session")])]
        assert [s["topic"] for s in parse_schedule(_multi_tab_bytes(tabs, "Sample schedule"))] == ["Only session"]


class TestPlannedAndActualDates:
    """Schedules like the Techedge one carry Planned Date / Planned Day next to Actual
    Date / Actual Day. Sessions run on the actual date; the planned one is only kept
    to measure variance."""

    def test_actual_date_is_the_session_date_even_when_planned_comes_first(self):
        header = ["s. no.", "planned date", "planned day", "actual date", "actual day", "variance", "module"]
        cols = _find_columns(header)
        assert cols["date"] == 3
        assert cols["planned_date"] == 1

    def test_expected_date_counts_as_planned(self):
        cols = _find_columns(["expected date", "date", "topic"])
        assert cols["date"] == 1
        assert cols["planned_date"] == 0

    def test_plain_date_column_has_no_planned_date(self):
        cols = _find_columns(["date", "start time", "end time", "topic"])
        assert cols["date"] == 0
        assert cols["planned_date"] is None

    def test_only_a_planned_column_is_still_used_as_the_date(self):
        cols = _find_columns(["planned date", "topic"])
        assert cols["date"] == 0
        assert cols["planned_date"] is None

    def test_techedge_layout_end_to_end(self):
        rows = [
            ["S. No.", "Planned Date ", "Planned Day", "Actual Date", "Actual Day", "Variance",
             "Module", "Session Duration (Hrs.)", "Time (IST)", "Mentor"],
            [None, None, None, None, None, None, "Broaden"],                       # phase heading row
            [1, "22-10-2026", "Thursday", "22-10-2026", "Thursday", 0,
             "Reimagine Architecture", 1.5, "3:45 PM-5:15 PM", "Ravi Kumar"],
            [7, None, None, "17-11-2026", "Tuesday", None,                         # added, never planned
             "Recap session-1", 3, "9:30 AM-12:30 PM", "Ravi Kumar"],
            [9, "17-11-2026", "Tuesday", "01-12-2026", "Tuesday", -14,
             "Immerse 1", 6, "9:30 AM--3:30 PM", "Ravi Kumar"],
        ]
        sessions = parse_schedule(_wb_bytes(rows))
        assert [(s["date"], s["planned_date"]) for s in sessions] == [
            ("2026-10-22", "2026-10-22"),
            ("2026-11-17", None),
            ("2026-12-01", "2026-11-17"),
        ]
        assert sessions[2]["start_time"] == "09:30" and sessions[2]["end_time"] == "15:30"
        assert sessions[2]["topic"] == "Immerse 1"
