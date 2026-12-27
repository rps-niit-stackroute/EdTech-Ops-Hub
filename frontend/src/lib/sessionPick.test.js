import { EMPTY_ROW, groupSessions, moduleKey, resolveRows, suggestRef } from "./sessionPick";

const s = (date, module, extra = {}) => ({ ref: `${date}|${moduleKey(module)}`, date, module, state: "missing", saved: null, extra: false, reserve: false, ...extra });
const row = (patch) => ({ ...EMPTY_ROW, ...patch });

test("module names are compared like the server does", () => {
  expect(moduleKey(" Module 1 -  Intro ")).toBe(moduleKey("module 1: intro"));
  expect(new Set(["C", "C++", "C#"].map(moduleKey)).size).toBe(3);
});

test("guesses only when there is no doubt", () => {
  const two = [s("2027-01-13", "A"), s("2027-01-13", "B")];
  expect(suggestRef(two, "2027-01-13")).toBe("");
  expect(suggestRef([two[0], { ...two[1], saved: { present: 1 } }], "2027-01-13")).toBe(two[0].ref);
  expect(suggestRef([two[0], s("2027-01-13", "Reserve Slot", { reserve: true })], "2027-01-13")).toBe(two[0].ref);
  expect(suggestRef(two, "2027-01-14")).toBe("");
  expect(suggestRef(two, "")).toBe("");
});

test("two files from one day are not both given the same session", () => {
  const out = resolveRows([row({ fileDate: "2027-01-13" }), row({ fileDate: "2027-01-13" })], [s("2027-01-13", "A")]);
  expect(out.map((r) => r.ref)).toEqual(["2027-01-13|a", ""]);
});

test("a choice from another program is dropped", () => {
  const [r] = resolveRows([row({ ref: "2020-01-01|old" })], [s("2027-01-13", "A")]);
  expect(r.ref).toBe("");
  expect(r.ready).toBe(false);
});

test("attendance already saved off the schedule is noticed by name and date", () => {
  const list = [s("2027-01-13", "Doubt clearing", { extra: true, saved: { present: 3, enrolled: 4 } })];
  const pick = row({ ref: "extra", fileDate: "2027-01-13", name: "doubt  clearing" });
  expect(resolveRows([pick], list)[0]).toMatchObject({ ready: false, saved: { present: 3 } });
  expect(resolveRows([{ ...pick, replace: true }], list)[0].ready).toBe(true);
});

test("groups put the file's date first and saved sessions last", () => {
  const groups = groupSessions([s("2027-01-10", "Old", { state: "recorded", saved: { present: 1 } }), s("2027-01-12", "Missed"),
    s("2027-01-13", "This"), s("2027-01-20", "Next", { state: "upcoming" })], "2027-01-13");
  expect(groups.map((g) => [g.label, g.items.map((i) => i.module)])).toEqual([
    ["On the file's date", ["This"]], ["Attendance pending", ["Missed"]], ["Upcoming", ["Next"]], ["Already saved or not needed", ["Old"]]]);
});
