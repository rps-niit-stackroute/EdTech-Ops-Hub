import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, useLocation } from "react-router-dom";
import { api } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import Dashboard from "./Dashboard";

jest.mock("@/lib/api", () => ({ api: { get: jest.fn() } }));
jest.mock("@/context/AuthContext", () => ({ useAuth: jest.fn() }));

const s = (program_id, date, module, extra) => ({
  program_id, date, module, ref: `${date}|${module.toLowerCase()}`, start_time: "10:00", end_time: "12:00", mentors: ["Asha"], hours: 2,
  bucket: "completed", state: "recorded", present: 8, enrolled: 10, reserve: false, extra: false, ...extra });
const missing = { bucket: "pending", state: "missing", present: 0, enrolled: 0 };
const upcoming = { bucket: "pending", state: "upcoming", present: 0, enrolled: 0 };
const p = (id, name, client, extra) => ({ id, name, client, status: "active", owner_name: "Dev", total: 4, completed: 1, missing: 1,
  attendance_pct: 80, next: { date: "2027-01-20", start_time: "10:00" }, ...extra });
const DATA = {
  today: "2027-01-15", first_date: "2026-01-01", reminders_start: "2027-01-01",
  programs: [p("p1", "Cloud", "Acme"), p("p2", "Cloud", "Beta", { missing: 0, attendance_pct: null, next: null })],
  sessions: [
    s("p1", "2026-11-03", "Old Module", missing),
    s("p1", "2027-01-04", "Module 1"), s("p1", "2027-01-05", "Module 2", missing),
    s("p1", "2027-01-06", "Kick-off", { bucket: "checking" }), s("p1", "2027-01-20", "Module 3", upcoming),
    s("p2", "2027-01-21", "Module A", { ...upcoming, mentors: ["Ben"], hours: 3 }),
  ],
  clashes: [{ date: "2027-01-20", mentor: "Asha", program_a: "Cloud", program_b: "Other", time_a: "10:00 - 12:00", time_b: "11:00 - 13:00", program_ids: ["p1", null] }],
};
const change = (id, change_type, extra) => ({ id, change_type, program_id: "p1", program_name: "Cloud", topic: "Module 9", changed_at: new Date().toISOString(),
  before: { date: "2027-01-10", start_time: "10:00", end_time: "11:00", duration: 1 }, after: { date: "2027-01-12", start_time: "14:00", end_time: "16:00", duration: 2 }, ...extra });

let address;
function Address() { address = useLocation().search; return null; }
function show({ data = DATA, changes = [], role = "admin", at = "/" } = {}) {
  useAuth.mockReturnValue({ user: { role } });
  api.get.mockImplementation((url) => (url === "/dashboard" ? Promise.resolve({ data }) : Promise.resolve({ data: { changes } })));
  return render(<MemoryRouter initialEntries={[at]}><Dashboard /><Address /></MemoryRouter>);
}
const value = (id) => screen.getByTestId(`tile-${id}-value`).textContent;
const sheetRows = () => screen.getAllByTestId("sheet-session").map((r) => within(r).getByText(/Module|Kick-off/).textContent);

beforeEach(() => jest.clearAllMocks());

test("shows this month's figures", async () => {
  show();
  expect(await screen.findByTestId("tile-sessions-value")).toHaveTextContent("4");
  expect(screen.getByTestId("tile-sessions")).toHaveTextContent("1 completed, 2 still to come · 9 hours");
  expect([value("missing"), value("checking"), value("attendance"), value("clashes")]).toEqual(["1", "1", "80%", "1"]);
  expect(screen.getByTestId("month-label")).toHaveTextContent("January 2027");
  expect(screen.queryByText(/health/i)).not.toBeInTheDocument();
});

test("nothing is marked as a problem when there is none", async () => {
  show({ data: { ...DATA, sessions: [DATA.sessions[1]], clashes: [] } });
  expect(await screen.findByTestId("tile-clashes-value")).not.toHaveClass("text-red-700");
  expect(screen.getByTestId("tile-missing-value")).not.toHaveClass("text-red-700");
  expect(screen.getByTestId("tile-clashes")).toBeDisabled();
});

test("attendance missing from before reminders began is counted but not marked red", async () => {
  show({ at: "/?month=2026-11" });
  expect(await screen.findByTestId("tile-missing-value")).toHaveTextContent("1");
  expect(screen.getByTestId("tile-missing-value")).not.toHaveClass("text-red-700");
  expect(screen.getByTestId("tile-missing")).toHaveTextContent("before reminders start on 01 Jan 2027");
});

test("a number opens the sessions behind it, and the list can be narrowed", async () => {
  const user = userEvent.setup();
  show();
  await user.click(await screen.findByTestId("tile-missing"));
  expect(sheetRows()).toEqual(["Module 2"]);
  expect(screen.getByRole("link", { name: "Add attendance" })).toHaveAttribute("href", "/attendance?program=p1&session=2027-01-05%7Cmodule%202");
  await user.click(screen.getByTestId("sheet-show-checking"));
  expect(sheetRows()).toEqual(["Kick-off"]);
  expect(screen.getByRole("link", { name: "Decide" })).toHaveAttribute("href", "/all-programs?month=1&year=2027&tab=checking");
});

test("the Sessions list holds as many as its tile says", async () => {
  const user = userEvent.setup();
  show();
  await user.click(await screen.findByTestId("tile-sessions"));
  expect(sheetRows()).toEqual(["Module 1", "Module 2", "Module 3", "Module A"]);
});

test("the client filter changes every figure, and is kept in the address", async () => {
  const user = userEvent.setup();
  show();
  await user.click(await screen.findByTestId("filter-client"));
  await user.click(await screen.findByRole("option", { name: "Beta" }));
  expect(value("sessions")).toBe("1");
  expect(value("clashes")).toBe("0");
  expect(screen.getAllByTestId("dashboard-program")).toHaveLength(1);
  expect(address).toBe("?client=Beta");
  await user.click(screen.getByTestId("filter-clear"));
  expect(value("sessions")).toBe("4");
});

test("picking a client drops a program that isn't theirs", async () => {
  const user = userEvent.setup();
  show({ at: "/?program=p1" });
  await user.click(await screen.findByTestId("filter-client"));
  await user.click(await screen.findByRole("option", { name: "Beta" }));
  expect(address).toBe("?client=Beta");
});

test("moving through the months, and out of an empty one", async () => {
  const user = userEvent.setup();
  show({ at: "/?month=2026-12" });
  expect(await screen.findByTestId("month-empty")).toHaveTextContent("No sessions in December 2026.");
  await user.click(screen.getByTestId("month-elsewhere"));
  expect(screen.getByTestId("month-label")).toHaveTextContent("January 2027");
  await user.click(screen.getByTestId("month-next"));
  expect(address).toBe("?month=2027-02");
  await user.click(screen.getByTestId("month-today"));
  expect(address).toBe("");
});

test("a month that isn't one falls back to this month", async () => {
  show({ at: "/?month=2027-13" });
  expect(await screen.findByTestId("month-label")).toHaveTextContent("January 2027");
});

test("the chart has a table with the same numbers, which switches month too", async () => {
  const user = userEvent.setup();
  show();
  await user.click(await screen.findByTestId("months-as-table"));
  const table = screen.getByTestId("months-table");
  expect(within(table).getByRole("row", { name: "January 2027 1 1 2" })).toBeInTheDocument();
  await user.click(within(table).getByRole("button", { name: "November 2026" }));
  expect(screen.getByTestId("month-label")).toHaveTextContent("November 2026");
});

test("coming up, mentors and programs open their own sessions", async () => {
  const user = userEvent.setup();
  show();
  expect((await screen.findAllByTestId("coming-up-row")).map((r) => r.textContent)).toEqual([
    expect.stringContaining("Module 3"), expect.stringContaining("Module A")]);
  expect(screen.getAllByTestId("mentor-row").map((r) => r.textContent)).toEqual(["Asha6 h · 3 sessions", "Ben3 h · 1 session"]);
  await user.click(screen.getAllByTestId("mentor-row")[1]);
  expect(sheetRows()).toEqual(["Module A"]);
  await user.keyboard("{Escape}");
  await user.click(screen.getAllByTestId("dashboard-program")[0]);
  expect(screen.getByRole("heading", { name: "Cloud - Acme" })).toBeInTheDocument();
  expect(sheetRows()).toHaveLength(5);
  expect(screen.getByRole("link", { name: "Open program" })).toHaveAttribute("href", "/programs?program=p1");
});

test("the program table sorts by the column clicked", async () => {
  const user = userEvent.setup();
  show({ data: { ...DATA, programs: [p("a", "Beta course", "X"), p("b", "Alpha course", "Y", { missing: 9 })] } });
  const names = () => screen.getAllByTestId("dashboard-program").map((r) => within(r).getByRole("button").textContent);
  await screen.findAllByTestId("dashboard-program");
  expect(names()).toEqual(["Alpha course", "Beta course"]);
  await user.click(screen.getByTestId("sort-missing"));
  expect(names()).toEqual(["Beta course", "Alpha course"]);
  await user.click(screen.getByTestId("sort-name"));
  expect(names()).toEqual(["Alpha course", "Beta course"]);
});

test("a clash lists both programs", async () => {
  const user = userEvent.setup();
  show();
  await user.click(await screen.findByTestId("tile-clashes"));
  expect(screen.getByTestId("sheet-clash")).toHaveTextContent("10:00 - 12:00: Cloud11:00 - 13:00: Other");
});

test("schedule changes take one line until opened, with cancellations first", async () => {
  const user = userEvent.setup();
  show({ changes: [change("c1", "rescheduled"), change("c2", "cancelled")] });
  const strip = await screen.findByTestId("dashboard-changes");
  expect(strip).toHaveTextContent("1 session cancelled and 1 other schedule change in the last 7 days");
  expect(within(strip).getByRole("link", { name: "Review SOW impact" })).toHaveAttribute("href", "/sow");
  expect(screen.queryByTestId("change-row")).not.toBeInTheDocument();
  await user.click(screen.getByTestId("changes-toggle"));
  const rows = screen.getAllByTestId("change-row");
  expect(rows[0]).toHaveTextContent("Cancelled, was 10 Jan, 10:00–11:00");
  expect(rows[1]).toHaveTextContent("10 Jan, 10:00–11:00 → 12 Jan, 14:00–16:00 (1h → 2h)");
});

test("no strip when nothing changed", async () => {
  show();
  await screen.findByTestId("dashboard-tiles");
  expect(screen.queryByTestId("dashboard-changes")).not.toBeInTheDocument();
});

test("a viewer sees the sessions but no way into pages they can't open", async () => {
  const user = userEvent.setup();
  const blank = { ...DATA, sessions: DATA.sessions.map((x) => ({ ...x, module: "" })) };
  show({ role: "viewer", data: blank, changes: [change("c1", "cancelled")] });
  await user.click(await screen.findByTestId("tile-missing"));
  expect(screen.getByTestId("sheet-session")).toHaveTextContent("Session");
  await user.keyboard("{Escape}");
  await user.click(screen.getAllByTestId("dashboard-program")[0]);
  expect(screen.queryByRole("link")).not.toBeInTheDocument();
});

test("a failed load offers another try", async () => {
  const user = userEvent.setup();
  jest.spyOn(console, "error").mockImplementation(() => {});
  useAuth.mockReturnValue({ user: { role: "admin" } });
  api.get.mockRejectedValue(new Error("down"));
  render(<MemoryRouter><Dashboard /></MemoryRouter>);
  expect(await screen.findByTestId("dashboard-error")).toBeInTheDocument();
  api.get.mockImplementation((url) => Promise.resolve({ data: url === "/dashboard" ? DATA : { changes: [] } }));
  await user.click(screen.getByRole("button", { name: "Try again" }));
  await waitFor(() => expect(screen.getByTestId("dashboard-page")).toBeInTheDocument());
});

test("no programs at all", async () => {
  show({ data: { ...DATA, programs: [], sessions: [], clashes: [] } });
  expect(await screen.findByTestId("programs-panel")).toHaveTextContent("No programs here yet.");
  expect(screen.queryByTestId("month-empty")).not.toBeInTheDocument();
});
