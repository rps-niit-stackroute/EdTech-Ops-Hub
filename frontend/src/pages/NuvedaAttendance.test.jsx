import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { api } from "@/lib/api";
import { toast } from "sonner";
import Attendance from "./Attendance";
import NuvedaAttendance from "./NuvedaAttendance";

jest.mock("@/lib/api", () => ({ api: { get: jest.fn(), post: jest.fn() } }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn(), info: jest.fn() } }));

function xlsxFile(name) {
  return new File(["x"], name, { type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" });
}

function blobResponse(info, fname = "Tracker_25-11-26.xlsx") {
  return {
    data: new Blob(["xlsx"]),
    headers: {
      "x-process-info": encodeURIComponent(JSON.stringify(info)),
      "x-output-filename": encodeURIComponent(fname),
    },
  };
}

const PREVIEW = {
  delivery_title: "Acme - Data Program",
  sessions: [
    { key: "2026-11-23T10:30", date: "2026-11-23", start: "10:30", end: "13:00", title: "Kickoff",
      suggested_name: "Kickoff", facilitator: "Fac", logged_in: 20, already_in_tracker: true },
    { key: "2026-11-25T10:30", date: "2026-11-25", start: "10:30", end: "13:00", title: "Deep Dive",
      suggested_name: "Data Contracts", facilitator: "Fac", logged_in: 16, already_in_tracker: false },
  ],
};

const session = (date, module) => ({ ref: `${date}|${module.toLowerCase()}`, date, module, extra: false, state: "missing", reserve: false, saved: null });

const RESULT = {
  sessions_processed: 1,
  skipped: [{ date: "2026-11-23", title: "Kickoff" }],
  days: [{
    session_name: "Data Contracts", session_date: "2026-11-25", window: "10:30-13:00",
    enrolled: 4, present: 2, absent: 2, unmatched: ["Stray Person"], needs_review: [],
    nuveda_yes_below_threshold: ["Ben Paul"],
    nuveda_marked_no_login: ["Cara Dsouza"],
    left_mid_session: [{ name: "Asha Rao", away_minutes: 40, logins: 2 }],
  }],
};

function mockApi({ preview = PREVIEW, process = RESULT } = {}) {
  api.post.mockImplementation((url) => {
    if (url === "/attendance/nuveda/preview") {
      return preview instanceof Error ? Promise.reject(preview) : Promise.resolve({ data: preview });
    }
    if (url === "/attendance/nuveda") return Promise.resolve(blobResponse(process));
    return Promise.reject(new Error("unexpected " + url));
  });
}

async function addFiles(user, { program = true } = {}) {
  if (program) {
    await user.click(screen.getByTestId("nuveda-program-select"));
    await user.click(await screen.findByRole("option", { name: "Prog" }));
  }
  await user.upload(screen.getByTestId("nuveda-tracker-input"), xlsxFile("Tracker_23-11-26.xlsx"));
  await user.upload(screen.getByTestId("nuveda-report-input"), xlsxFile("nuveda.xlsx"));
  await waitFor(() => expect(screen.getAllByTestId("nuveda-session-row")).toHaveLength(2));
}

beforeEach(() => {
  jest.clearAllMocks();
  api.get.mockImplementation((url) => Promise.resolve({ data: url === "/meta"
    ? { programs: [{ id: "p1", name: "Prog", has_schedule: true }] }
    : { sessions: [session("2026-11-23", "Kickoff"), session("2026-11-25", "Data Contracts")] } }));
  URL.createObjectURL = jest.fn(() => "blob:mock");
  URL.revokeObjectURL = jest.fn();
});

describe("Attendance page — platforms", () => {
  test("Teams is the default; Nuveda is its own section", async () => {
    const user = userEvent.setup();
    render(<Attendance />);
    expect(screen.getByTestId("attendance-tab-single")).toBeInTheDocument();
    expect(screen.queryByTestId("nuveda-attendance")).not.toBeInTheDocument();
    await user.click(screen.getByTestId("attendance-platform-nuveda"));
    expect(await screen.findByTestId("nuveda-attendance")).toBeInTheDocument();
    expect(screen.queryByTestId("attendance-tab-single")).not.toBeInTheDocument();
  });
});

describe("Nuveda attendance", () => {
  test("preview ticks only sessions the tracker doesn't have, named from the schedule", async () => {
    mockApi();
    const user = userEvent.setup();
    render(<NuvedaAttendance />);
    await addFiles(user);

    const [first, second] = screen.getAllByTestId("nuveda-session-row");
    expect(within(first).getByTestId("nuveda-session-check")).toHaveAttribute("data-state", "unchecked");
    expect(within(first).getByTestId("nuveda-session-existing")).toBeInTheDocument();
    expect(within(second).getByTestId("nuveda-session-check")).toHaveAttribute("data-state", "checked");
    await waitFor(() => expect(within(second).getByTestId("nuveda-session-select")).toHaveTextContent("Data Contracts"));
    expect(within(first).queryByTestId("nuveda-session-select")).not.toBeInTheDocument();

    const fd = api.post.mock.calls.find(([u]) => u === "/attendance/nuveda/preview")[1];
    expect(fd.get("report").name).toBe("nuveda.xlsx");
    expect(fd.get("tracker").name).toBe("Tracker_23-11-26.xlsx");
  });

  test("processes the ticked sessions and shows the login-time checks", async () => {
    mockApi();
    const user = userEvent.setup();
    render(<NuvedaAttendance />);
    await addFiles(user);

    await user.click(screen.getByTestId("nuveda-process-btn"));

    await waitFor(() => expect(screen.getByTestId("nuveda-success")).toBeInTheDocument());
    const fd = api.post.mock.calls.find(([u]) => u === "/attendance/nuveda")[1];
    expect(fd.getAll("session_keys")).toEqual(["2026-11-25T10:30"]);
    expect(fd.getAll("session_names")).toEqual(["Data Contracts"]);
    expect(fd.getAll("session_dates")).toEqual(["2026-11-25"]);
    expect(fd.getAll("schedule_refs")).toEqual(["2026-11-25|data contracts"]);
    expect(fd.get("threshold")).toBe("50");
    expect(fd.get("program_id")).toBe("p1");

    expect(screen.getByTestId("nuveda-day-yes-short")).toHaveTextContent("Ben Paul");
    expect(screen.getByTestId("nuveda-day-no-login")).toHaveTextContent("Cara Dsouza");
    expect(screen.getByTestId("nuveda-day-away")).toHaveTextContent("Asha Rao (40 min)");
    expect(screen.getByTestId("nuveda-day-unmatched")).toHaveTextContent("Stray Person");
    expect(screen.getByTestId("nuveda-skipped")).toHaveTextContent("23 Nov 2026");
    expect(screen.getByTestId("nuveda-download-btn")).toHaveTextContent("Tracker_25-11-26.xlsx");
    expect(toast.success).toHaveBeenCalledWith("1 Nuveda session(s) added to the tracker.");
  });

  test("ticking an existing session sends it too", async () => {
    mockApi();
    const user = userEvent.setup();
    render(<NuvedaAttendance />);
    await addFiles(user);
    await user.click(within(screen.getAllByTestId("nuveda-session-row")[0]).getByTestId("nuveda-session-check"));
    await user.click(screen.getByTestId("nuveda-process-btn"));
    await waitFor(() => expect(screen.getByTestId("nuveda-success")).toBeInTheDocument());
    const fd = api.post.mock.calls.find(([u]) => u === "/attendance/nuveda")[1];
    expect(fd.getAll("session_keys")).toEqual(["2026-11-23T10:30", "2026-11-25T10:30"]);
  });

  test("nothing ticked keeps the button disabled", async () => {
    mockApi();
    const user = userEvent.setup();
    render(<NuvedaAttendance />);
    expect(screen.getByTestId("nuveda-process-btn")).toBeDisabled();
    await addFiles(user);
    expect(screen.getByTestId("nuveda-process-btn")).toBeEnabled();
    await user.click(within(screen.getAllByTestId("nuveda-session-row")[1]).getByTestId("nuveda-session-check"));
    expect(screen.getByTestId("nuveda-process-btn")).toBeDisabled();
  });

  test("a session that isn't on the schedule has to be matched first", async () => {
    mockApi({ preview: { ...PREVIEW, sessions: [PREVIEW.sessions[0], { ...PREVIEW.sessions[1], key: "2026-11-26T10:30", date: "2026-11-26" }] } });
    const user = userEvent.setup();
    render(<NuvedaAttendance />);
    await addFiles(user);
    expect(await screen.findByTestId("nuveda-no-guess")).toHaveTextContent("Nothing is on the schedule for 26 Nov 2026");
    expect(screen.getByTestId("nuveda-process-btn")).toBeDisabled();
    await user.click(screen.getByTestId("nuveda-session-select"));
    await user.click(await screen.findByRole("option", { name: "Not on the schedule" }));
    expect(screen.getByTestId("nuveda-session-name")).toHaveValue("Deep Dive");
    expect(screen.getByTestId("nuveda-process-btn")).toBeEnabled();
  });

  test("no program selected keeps the button disabled", async () => {
    mockApi();
    const user = userEvent.setup();
    render(<NuvedaAttendance />);
    await addFiles(user, { program: false });
    expect(screen.getByTestId("nuveda-process-btn")).toBeDisabled();
  });

  test("an unreadable report shows the server's reason", async () => {
    mockApi({ preview: Object.assign(new Error("bad"), { response: { data: { detail: "No session tabs found." } } }) });
    const user = userEvent.setup();
    render(<NuvedaAttendance />);
    await user.upload(screen.getByTestId("nuveda-report-input"), xlsxFile("wrong.xlsx"));
    expect(await screen.findByTestId("nuveda-preview-error")).toHaveTextContent("No session tabs found.");
    expect(screen.queryByTestId("nuveda-session-list")).not.toBeInTheDocument();
  });

  test("a processing failure shows the error card and keeps the choices", async () => {
    mockApi();
    api.post.mockImplementation((url) => {
      if (url === "/attendance/nuveda/preview") return Promise.resolve({ data: PREVIEW });
      const body = JSON.stringify({ detail: "Every session is already in the tracker." });
      return Promise.reject(Object.assign(new Error("x"), { response: { data: { text: () => Promise.resolve(body) } } }));
    });
    const user = userEvent.setup();
    render(<NuvedaAttendance />);
    await addFiles(user);
    await user.click(screen.getByTestId("nuveda-process-btn"));
    expect(await screen.findByTestId("nuveda-error")).toHaveTextContent("Every session is already in the tracker.");
    await user.click(screen.getByRole("button", { name: /try again/i }));
    expect(screen.queryByTestId("nuveda-error")).not.toBeInTheDocument();
    expect(screen.getByTestId("nuveda-process-btn")).toBeEnabled();
  });
});
