import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { api } from "@/lib/api";
import { toast } from "sonner";
import Workspace from "./Workspace";

jest.mock("@/lib/api", () => ({ api: { get: jest.fn(), post: jest.fn(), put: jest.fn(), delete: jest.fn() } }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));

const base = { program_id: "p1", program_name: "Cloud Batch 1" };
const DATA = {
  today: "2027-01-20", start_date: "2027-01-01",
  todos: [
    { ...base, kind: "attendance", ref: "2027-01-13|kick-off", date: "2027-01-13", module: "Kick-off", days: 7, late: true, label: "Kick-off" },
    { ...base, kind: "gap", ref: "2027-01-22|module 3", date: "2027-01-22", module: "Module 3", missing: ["mentor"] },
    { ...base, kind: "sow", state: "changed", month: 1, year: 2027, month_label: "January 2027", date: "2027-01-20" },
  ],
  programs: [{ id: "p1", name: "Cloud Batch 1", client: "Acme", covering_for: "Ben", sessions: 10, held: 4,
    next: { date: "2027-01-22", module: "Module 3" }, todo: 3, has_schedule: true }],
};
const NOTES = [{ id: "n1", text: "Call the client", program_id: "p1", due_date: "2027-01-18", done: false }];

function open(data = DATA) {
  api.get.mockImplementation((url) => Promise.resolve({ data: url === "/workspace" ? data : { notes: NOTES } }));
  render(<MemoryRouter><Workspace /></MemoryRouter>);
  return userEvent.setup();
}

beforeEach(() => jest.clearAllMocks());

test("lists what each program needs, with a link to do it", async () => {
  open();
  const rows = await screen.findAllByTestId("todo-row");
  expect(rows).toHaveLength(3);
  expect(rows[0]).toHaveTextContent("Attendance for Kick-off");
  expect(rows[0]).toHaveTextContent("7 days ago");
  expect(within(rows[0]).getByTestId("todo-late")).toBeInTheDocument();
  expect(within(rows[0]).getByRole("link", { name: "Add attendance" }))
    .toHaveAttribute("href", "/attendance?program=p1&session=2027-01-13%7Ckick-off");
  expect(rows[1]).toHaveTextContent("No mentor on the schedule for Module 3");
  expect(within(rows[2]).getByRole("link")).toHaveAttribute("href", "/sow?program=p1&month=1&year=2027");
  expect(screen.getByTestId("my-program-row")).toHaveTextContent("covering for Ben");
  expect(screen.getByTestId("my-program-row")).toHaveTextContent("4 of 10");
});

test("the list can be narrowed to one kind", async () => {
  const user = open();
  await user.click(await screen.findByTestId("todo-show-sow"));
  expect(screen.getAllByTestId("todo-row")).toHaveLength(1);
});

test("not needed asks for a reason and can be undone", async () => {
  const user = open();
  api.post.mockResolvedValue({ data: { ok: true } });
  await user.click(await screen.findByTestId("todo-not-needed"));
  expect(screen.getByTestId("not-needed-reason")).toHaveValue("Kick-off");
  await user.clear(screen.getByTestId("not-needed-reason"));
  expect(screen.getByTestId("not-needed-save")).toBeDisabled();
  await user.type(screen.getByTestId("not-needed-reason"), "Welcome call");
  await user.click(screen.getByTestId("not-needed-save"));
  await waitFor(() => expect(toast.success).toHaveBeenCalled());
  expect(api.post).toHaveBeenCalledWith("/programs/p1/attendance-not-needed", { ref: "2027-01-13|kick-off", reason: "Welcome call", undo: false });
  toast.success.mock.calls[0][1].action.onClick();
  await waitFor(() => expect(api.post).toHaveBeenLastCalledWith("/programs/p1/attendance-not-needed", { ref: "2027-01-13|kick-off", reason: "", undo: true }));
});

test("says when reminders start", async () => {
  open({ ...DATA, today: "2026-12-27", todos: [] });
  expect(await screen.findByTestId("todo-start-note")).toHaveTextContent("Reminders start on 1 January 2027.");
  expect(screen.getByTestId("todo-empty")).toBeInTheDocument();
});

test("a failed load can be retried", async () => {
  api.get.mockRejectedValue(new Error("down"));
  render(<MemoryRouter><Workspace /></MemoryRouter>);
  expect(await screen.findByTestId("workspace-error")).toBeInTheDocument();
});

describe("notes", () => {
  test("add, tick off and delete", async () => {
    const user = open();
    api.post.mockResolvedValue({ data: {} }); api.put.mockResolvedValue({ data: {} }); api.delete.mockResolvedValue({ data: {} });
    expect(await screen.findByTestId("note-row")).toHaveTextContent("Cloud Batch 1 - Acme · due 18 Jan 2027");
    await user.click(screen.getByTestId("note-program"));
    expect((await screen.findAllByRole("option")).map((o) => o.textContent)).toEqual(["No program", "Cloud Batch 1 - Acme"]);
    await user.keyboard("{Escape}");
    expect(screen.getByTestId("note-save")).toBeDisabled();
    await user.type(screen.getByTestId("note-text"), "Send the deck");
    await user.click(screen.getByTestId("note-save"));
    expect(api.post).toHaveBeenCalledWith("/notes", { text: "Send the deck", program_id: null, due_date: null });
    await waitFor(() => expect(screen.getByTestId("note-text")).toHaveValue(""));
    await user.click(screen.getByTestId("note-done"));
    expect(api.put).toHaveBeenCalledWith("/notes/n1", { done: true });
    await user.click(screen.getByTestId("note-delete"));
    expect(api.delete).toHaveBeenCalledWith("/notes/n1");
  });

  test("a note that couldn't be saved stays in the box", async () => {
    const user = open();
    api.post.mockRejectedValue({ response: { data: { detail: "Keep a note under 2,000 characters" } } });
    await user.type(await screen.findByTestId("note-text"), "Long");
    await user.click(screen.getByTestId("note-save"));
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith("Keep a note under 2,000 characters"));
    expect(screen.getByTestId("note-text")).toHaveValue("Long");
  });
});
