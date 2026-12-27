import { byMentor, chartMonths, kindOf, monthLabel, nearestMonth, shiftMonth, tally, trend } from "./dashboard";

const s = (date, extra) => ({ date, bucket: "completed", state: "recorded", mentors: ["Asha"], hours: 2, present: 0, enrolled: 0, ...extra });
const upcoming = { bucket: "pending", state: "upcoming" };
const missing = { bucket: "pending", state: "missing" };

test("months step over the year end in both directions", () => {
  expect(shiftMonth("2026-12", 1)).toBe("2027-01");
  expect(shiftMonth("2026-01", -1)).toBe("2025-12");
  expect(shiftMonth("2026-05", -17)).toBe("2024-12");
  expect(monthLabel("2026-12")).toBe("December 2026");
  expect(monthLabel("2026-12", true)).toBe("Dec");
});

test("today's session is still to come, not missing", () => {
  expect(kindOf(s("2026-12-01", { bucket: "pending", state: "today" }))).toBe("upcoming");
  expect(kindOf(s("2026-12-01", missing))).toBe("missing");
  expect(kindOf(s("2026-12-01", { bucket: "checking", state: "missing" }))).toBe("checking");
});

test("the total leaves out what needs checking or was ruled out; attendance is weighted by class size", () => {
  const t = tally([
    s("2026-12-01", { present: 9, enrolled: 10 }), s("2026-12-02", { present: 0, enrolled: 90 }),
    s("2026-12-03", { ...missing, hours: 1.25 }), s("2026-12-04", upcoming),
    s("2026-12-05", { bucket: "checking", hours: 8 }), s("2026-12-06", { bucket: "not_counted", hours: 8 }),
  ]);
  expect(t).toMatchObject({ completed: 2, missing: 1, upcoming: 1, checking: 1, not_counted: 1, total: 4, hours: 7.3, saved: 2, attendance: 9 });
  expect(tally([]).attendance).toBeNull();
});

test("mentors are listed by hours, and a co-mentored session counts for both", () => {
  expect(byMentor([s("2026-12-01", { mentors: ["Asha", "Ben"] }), s("2026-12-02", { mentors: ["Ben"], hours: 1.5 }),
    s("2026-12-03", { mentors: ["Cara"], bucket: "checking" })]))
    .toEqual([{ name: "Ben", hours: 3.5, sessions: 2 }, { name: "Asha", hours: 2, sessions: 1 }]);
});

test("the chart shows nine months back and two ahead, and always includes the chosen month", () => {
  const ends = (chosen) => { const m = chartMonths(chosen, "2026-12"); return [m.length, m[0], m[11]]; };
  expect(ends("2026-12")).toEqual([12, "2026-03", "2027-02"]);
  expect(ends("2026-03")).toEqual([12, "2026-03", "2027-02"]);
  expect(ends("2027-06")).toEqual([12, "2026-07", "2027-06"]);
  expect(ends("2025-12")).toEqual([12, "2025-12", "2026-11"]);
});

test("the trend counts each month's sessions by kind and ignores months outside it", () => {
  const rows = trend([s("2026-11-30"), s("2026-12-01"), s("2026-12-02", missing), s("2026-12-03", { bucket: "checking" }), s("2026-10-01")], ["2026-11", "2026-12"]);
  expect(rows).toEqual([
    { month: "2026-11", label: "Nov", completed: 1, missing: 0, upcoming: 0 },
    { month: "2026-12", label: "Dec", completed: 1, missing: 1, upcoming: 0 }]);
});

test("an empty month points to the next one with sessions, or else the last", () => {
  const all = [s("2026-07-01"), s("2026-11-02")];
  expect(nearestMonth(all, "2026-09")).toBe("2026-11");
  expect(nearestMonth(all, "2026-12")).toBe("2026-11");
  expect(nearestMonth([], "2026-12")).toBeNull();
});
