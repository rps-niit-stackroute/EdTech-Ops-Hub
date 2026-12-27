"""The month's Excel: the count sheet and the attendance layout."""
import io
from datetime import date

import openpyxl

import delivery_status as st
from monthly_export import _tab_name, build_monthly_excel
from tests.unit.test_delivery_status import rec, run, sess


def learners(**yes):
    return [{"name": n, "present": v} for n, v in yes.items()]


def program(name, sessions, records, client="Client A"):
    assessed = run(sessions, records)
    return {"name": name, "client": client, "owner": "Lead", "counts": st.month_counts(assessed), "sessions": assessed}


def build():
    a = program("Batch 1", [sess("2027-01-05", "Module 1"), sess("2027-01-12", "Module 2"), sess("2027-01-27", "Module 3"),
                            sess("2027-01-04", "Kick-off")],
                [rec("2027-01-05", "Module 1", learners=learners(Asha=True, Ben=False)),
                 rec("2027-01-12", "Module 2", learners=learners(Asha=True, Ben=True, Cara=True)),
                 rec("2027-01-04", "Kick-off", learners=learners(Asha=True))])
    b = program("=Risky name", [sess("2027-01-06")], [], client="Client B")
    return openpyxl.load_workbook(io.BytesIO(build_monthly_excel("January 2027", [a, b])))


def test_count_sheet():
    ws = build()["Session Count"]
    assert [c.value for c in ws[4]] == [1, "Client A", "Lead", "Batch 1", 2, 1, 3, 1]
    assert [c.value for c in ws[5]][3:] == ["'=Risky name", 0, 1, 1, 0]
    assert [c.value for c in ws[6]][3:] == ["Total", 2, 2, 4, 1]


def test_attendance_sheet():
    wb = build()
    ws = wb["Client A - Batch 1"]
    assert [ws.cell(8, c).value for c in (6, 7, 8)] == ["Module 1", "Module 2", "Module 3"]  # no kick-off
    assert ws.cell(9, 6).value.date() == date(2027, 1, 5)
    assert [ws.cell(10, c).value for c in (6, 7, 8)] == ["Completed", "Completed", "Pending"]
    rows = [[ws.cell(r, c).value for c in range(2, 9)] for r in (11, 12, 13, 14)]
    assert rows == [["Asha", 2, 2, 1, "Yes", "Yes", None], ["Ben", 2, 1, 0.5, "No", "Yes", None],
                    ["Cara", 2, 1, 0.5, None, "Yes", None], ["Present that day", None, None, None, 1, 3, None]]
    text = [str(c.value) for row in ws.iter_rows() for c in row if c.value]
    assert "1 more session is waiting under Needs Checking and not shown here." in text
    assert not any("@" in t for t in text)


def test_a_day_saved_before_names_were_kept_is_not_an_absence():
    p = program("Old", [sess("2027-01-05", "Module 1"), sess("2027-01-12", "Module 2")],
                [rec("2027-01-05", "Module 1", present=7), rec("2027-01-12", "Module 2", learners=learners(Asha=True))])
    ws = openpyxl.load_workbook(io.BytesIO(build_monthly_excel("January 2027", [p]))).worksheets[1]
    assert [ws.cell(11, c).value for c in range(2, 8)] == ["Asha", 1, 1, 1, None, "Yes"]
    assert ws.cell(12, 6).value == 7
    assert "No Yes/No list for 05 Jan" in ws.cell(14, 1).value


def test_tab_names_are_valid_and_unique():
    used = set()
    names = [_tab_name("Very long programme name for client: batch 1/2", used) for _ in range(3)]
    assert len({n.lower() for n in names}) == 3
    assert all(len(n) <= 31 and not set(n) & set("[]:*?/\\") for n in names)
    assert _tab_name("***", used) == "Program"


def test_long_tab_names_keep_the_batch():
    # Batch 1 has nothing this month: a bare "(2)" would sit on Batch 3's sheet.
    used = set()
    assert _tab_name("Abc - Operations Associate Program Batch 2", used) == "Abc - Operations Associ Batch 2"
    assert _tab_name("Abc - Operations Associate Program Batch 3", used) == "Abc - Operations Associ Batch 3"
    assert _tab_name("Xyz - Shop Assistant – Level 1 Batch 1", used) == "Xyz - Shop Assistant Batch 1"
    assert _tab_name("Globexcom - Warehouse and Stock Capability", used) == "Globexcom - Warehouse and Stock"
    assert all(len(n) <= 31 for n in used)
