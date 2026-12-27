import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { api } from "@/lib/api";
import { toast } from "sonner";
import Overview from "./Overview";

jest.mock("@/lib/api", () => ({ api: { get: jest.fn(), post: jest.fn(), put: jest.fn() } }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));

const s = (date, module, extra) => ({ ref: `${date}|${module.toLowerCase()}`, date, module, mentors: ["M"], bucket: "completed", state: "recorded",
  reasons: [], decision: null, decided_by: "", reserve: false, extra: false, saved: { present: 8, enrolled: 10 }, ...extra });
const PROGRAM = {
  id: "p1", name: "Cloud Batch 1", client: "Acme", status: "active", team_member: "Asha", owner_id: "u1", owner_name: "Asha",
  backup_id: null, backup_name: "", has_schedule: true, completed: 1, pending: 1, missing: 1, upcoming: 0, checking: 1, not_counted: 1, total: 2,
  sow: { state: "not_done", by: "", at: "" },
  sessions: [s("2027-01-05", "Module 1"), s("2027-01-06", "Module 2", { bucket: "pending", state: "missing", saved: null }),
    s("2027-01-04", "Kick-off", { bucket: "checking", reasons: ["Kick-off"] }),
    s("2027-01-08", "Reserve Slot", { bucket: "not_counted", decision: "skip", decided_by: "Admin", saved: null })],
};
const DATA = {
  month: 1, year: 2027, month_label: "January 2027", today: "2027-01-20",
  totals: { completed: 1, pending: 1, missing: 1, upcoming: 0, checking: 1, not_counted: 1, total: 2, sow: 1 },
  programs: [PROGRAM, { ...PROGRAM, id: "p2", name: "Idle Program", has_schedule: false, sessions: [], sow: { state: "none", by: "", at: "" } }],
  checking_elsewhere: [{ month: 11, year: 2026, month_label: "November 2026", count: 3 }],
};
const REVIEW = [{ id: "s9", program_id: "p1", program_name: "Cloud Batch 1", date: "2026-11-02", module: "Reserve Slot", label: "Reserve slot", mentor: "First Mentor", hours: 2 }];

async function open({ review = [] } = {}) {
  api.get.mockImplementation((url) => {
    if (url === "/overview") return Promise.resolve({ data: DATA });
    if (url === "/mentor-review") return Promise.resolve({ data: { sessions: review } });
    if (url === "/users") return Promise.resolve({ data: [{ id: "u1", name: "Asha", role: "team_member" }, { id: "u2", name: "Ben", role: "team_member" }, { id: "u3", name: "Vee", role: "viewer" }] });
    if (url === "/overview/export") return Promise.resolve({ data: new Blob(["x"]), headers: { "x-output-filename": "Month.xlsx" } });
    return Promise.reject(new Error(`unexpected ${url}`));
  });
  render(<Overview />);
  await screen.findByTestId("total-sessions");
  return userEvent.setup();
}

beforeEach(() => {
  jest.clearAllMocks();
  URL.createObjectURL = jest.fn(() => "blob:mock");
  URL.revokeObjectURL = jest.fn();
});

test("one row per program, with its sessions underneath", async () => {
  const user = await open();
  expect(screen.getAllByTestId("overview-row")).toHaveLength(1);
  expect(screen.getByTestId("overview-row")).toHaveTextContent("1 missing");
  expect(screen.getByTestId("total-sessions")).toHaveTextContent("2");
  expect(screen.getByTestId("overview-idle")).toHaveTextContent("Idle ProgramNo schedule uploaded");
  expect(screen.queryByTestId("overview-tab-mentors")).not.toBeInTheDocument();
  await user.click(screen.getByTestId("overview-expand"));
  const rows = screen.getAllByTestId("overview-session");
  expect(rows).toHaveLength(4);
  expect(rows[0]).toHaveTextContent("8 of 10 present");
  api.post.mockResolvedValue({ data: { updated: 1 } });
  await user.click(within(rows[3]).getByTestId("undo-decision"));
  expect(api.post).toHaveBeenCalledWith("/session-decisions", { decision: null, items: [{ program_id: "p1", ref: "2027-01-08|reserve slot" }] });
});

test("sessions that need checking are counted or left out together", async () => {
  const user = await open();
  api.post.mockResolvedValue({ data: { updated: 1 } });
  await user.click(screen.getByTestId("overview-tab-checking"));
  expect(screen.getByTestId("checking-row")).toHaveTextContent("Kick-off");
  expect(screen.getByTestId("decide-count")).toBeDisabled();
  await user.click(screen.getByTestId("checking-all"));
  await user.click(screen.getByTestId("decide-count"));
  expect(api.post).toHaveBeenCalledWith("/session-decisions", { decision: "count", items: [{ program_id: "p1", ref: "2027-01-04|kick-off" }] });
  await waitFor(() => expect(toast.success).toHaveBeenCalledWith("1 session counted."));
});

test("a link from the dashboard opens its month on the sessions to check", async () => {
  window.history.pushState({}, "", "/all-programs?month=7&year=2026&tab=checking");
  await open();
  window.history.pushState({}, "", "/");
  expect(api.get).toHaveBeenCalledWith("/overview", { params: { month: 7, year: 2026 } });
  expect(screen.getByTestId("checking-row")).toHaveTextContent("Kick-off");
});

test("other months still waiting are one click away, and months wrap round the year", async () => {
  const user = await open();
  await user.click(screen.getByTestId("overview-tab-checking"));
  await user.click(within(screen.getByTestId("checking-elsewhere")).getByRole("button"));
  expect(screen.getByTestId("month-label")).toHaveTextContent("November 2026");
  await user.click(screen.getByTestId("month-next"));
  await user.click(screen.getByTestId("month-next"));
  expect(screen.getByTestId("month-label")).toHaveTextContent("January 2027");
  await waitFor(() => expect(api.get).toHaveBeenCalledWith("/overview", { params: { month: 1, year: 2027 } }));
});

test("mentor review clears or keeps the ticked slots", async () => {
  const user = await open({ review: REVIEW });
  api.post.mockResolvedValue({ data: { updated: 1 } });
  await user.click(screen.getByTestId("overview-tab-mentors"));
  expect(screen.getByTestId("mentor-review-row")).toHaveTextContent("First Mentor, 2 hours");
  await user.click(screen.getByTestId("mentor-review-all"));
  await user.click(screen.getByTestId("review-clear"));
  expect(api.post).toHaveBeenCalledWith("/mentor-review", { session_ids: ["s9"], action: "clear" });
});

test("the owner and the person covering can be changed", async () => {
  const user = await open();
  await user.click(screen.getByTestId("overview-owner"));
  expect(screen.getByTestId("owner-save-btn")).toBeDisabled();
  await user.click(screen.getByTestId("backup-select"));
  expect(screen.queryByRole("option", { name: "Vee" })).not.toBeInTheDocument();
  await user.click(await screen.findByRole("option", { name: "Ben" }));
  api.put.mockResolvedValue({ data: { owner_id: "u1", owner_name: "Asha", backup_id: "u2", backup_name: "Ben" } });
  await user.click(screen.getByTestId("owner-save-btn"));
  expect(api.put).toHaveBeenCalledWith("/programs/p1/owner", { owner_id: "u1", backup_id: "u2" });
  await waitFor(() => expect(screen.queryByTestId("owner-editor")).not.toBeInTheDocument());
  expect(toast.success).toHaveBeenCalledWith(expect.stringMatching(/^Ben now covers /));
});

test("downloads the month, or one program", async () => {
  const user = await open();
  const now = new Date();
  await user.click(screen.getByTestId("overview-download"));
  await waitFor(() => expect(URL.createObjectURL).toHaveBeenCalledTimes(1));
  await waitFor(() => expect(screen.getByTestId("overview-download-one")).toBeEnabled());
  await user.click(screen.getByTestId("overview-download-one"));
  await waitFor(() => expect(api.get).toHaveBeenLastCalledWith("/overview/export", {
    params: { month: now.getMonth() + 1, year: now.getFullYear(), program_id: "p1" }, responseType: "blob" }));
});

test("a failed load says so", async () => {
  api.get.mockRejectedValue(new Error("down"));
  render(<Overview />);
  expect(await screen.findByTestId("overview-error")).toBeInTheDocument();
});
