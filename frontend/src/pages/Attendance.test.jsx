import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { api } from "@/lib/api";
import { toast } from "sonner";
import Attendance from "./Attendance";

jest.mock("@/lib/api", () => ({ api: { get: jest.fn(), post: jest.fn(), put: jest.fn() } }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn(), info: jest.fn() } }));

function xlsxFile(name = "tracker.xlsx") {
  return new File(["x"], name, { type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" });
}
function csvFile(name = "teams.csv") {
  return new File(["x"], name, { type: "text/csv" });
}

function apiError(response) {
  return Object.assign(new Error("mock api error"), { response });
}

function blobResponse(info, fname = "updated.xlsx") {
  return {
    data: new Blob(["xlsx"]),
    headers: {
      "x-process-info": encodeURIComponent(JSON.stringify(info)),
      "x-output-filename": encodeURIComponent(fname),
    },
  };
}

const PROGRAMS = [
  { id: "p1", name: "Prog", client: "Acme", has_schedule: true },
  { id: "p2", name: "No Schedule Prog", has_schedule: false },
];

const scheduled = (date, module, extra = {}) => ({
  ref: `${date}|${module.toLowerCase()}`, date, module, start_time: "10:00", end_time: "11:00",
  extra: false, state: "missing", reserve: false, saved: null, ...extra,
});
const SESSIONS = [scheduled("2026-05-22", "Security By Design"), scheduled("2026-05-23", "Cloud Basics"),
  scheduled("2026-10-07", "Session")];

function mockGet({ programs = PROGRAMS, sessions = SESSIONS } = {}) {
  api.get.mockImplementation((url) => Promise.resolve({
    data: url === "/meta" ? { programs } : { sessions, attendance_threshold: 50, today: "2026-10-08" },
  }));
}

// The session is matched once the program's schedule has loaded, so the button waits for it.
async function clickWhenReady(user, testid) {
  await waitFor(() => expect(screen.getByTestId(testid)).toBeEnabled());
  await user.click(screen.getByTestId(testid));
}

async function pickProgram(user, testid, name = "Prog - Acme") {
  await user.click(screen.getByTestId(testid));
  await user.click(await screen.findByRole("option", { name }));
}

beforeEach(() => {
  jest.clearAllMocks();
  mockGet();
  URL.createObjectURL = jest.fn(() => "blob:mock");
  URL.revokeObjectURL = jest.fn();
});

describe("Attendance — Single Session", () => {
  test("processes a session successfully", async () => {
    api.post.mockImplementation((url) => {
      if (url === "/attendance/detect-date") return Promise.resolve({ data: { session_date: "2026-05-22" } });
      if (url === "/attendance/update") {
        return Promise.resolve(blobResponse({
          enrolled: 5, present: 4, absent: 1, matched: 5, session_minutes: 90,
          absent_names: ["John"], uncertain: [], unmatched: [],
        }));
      }
      return Promise.reject(new Error("unexpected " + url));
    });
    const user = userEvent.setup();
    render(<Attendance />);

    await user.upload(screen.getByTestId("attendance-tracker-input"), xlsxFile());
    await user.upload(screen.getByTestId("attendance-teams-input"), csvFile());
    await waitFor(() => expect(screen.getByTestId("attendance-file-date")).toHaveTextContent("22 May 2026"));
    await pickProgram(user, "attendance-program-select");
    await clickWhenReady(user, "attendance-process-btn");

    await waitFor(() => expect(screen.getByTestId("attendance-success")).toBeInTheDocument());
    expect(screen.getByTestId("attendance-absent")).toBeInTheDocument();
    expect(toast.success).toHaveBeenCalledWith("Tracker updated successfully.");
  });

  test("date auto-detect failure falls back to manual entry silently", async () => {
    api.post.mockImplementation((url) => {
      if (url === "/attendance/detect-date") return Promise.reject(new Error("boom"));
      return Promise.reject(new Error("unexpected"));
    });
    const user = userEvent.setup();
    render(<Attendance />);
    await user.upload(screen.getByTestId("attendance-teams-input"), csvFile());
    await waitFor(() => expect(screen.getByTestId("attendance-teams-input").files[0]).toBeTruthy());
    expect(toast.error).not.toHaveBeenCalled();
  });

  test("no date detected shows an info toast", async () => {
    api.post.mockImplementation((url) => {
      if (url === "/attendance/detect-date") return Promise.resolve({ data: { session_date: null } });
      return Promise.reject(new Error("unexpected"));
    });
    const user = userEvent.setup();
    render(<Attendance />);
    await user.upload(screen.getByTestId("attendance-teams-input"), csvFile());
    await waitFor(() => expect(toast.info).toHaveBeenCalledWith("Couldn't find a date in the file. Please choose the session yourself."));
  });

  test("submit blocked without required fields", async () => {
    const user = userEvent.setup();
    render(<Attendance />);
    expect(screen.getByTestId("attendance-process-btn")).toBeDisabled();
    await user.click(screen.getByTestId("attendance-process-btn"));
    expect(api.post).not.toHaveBeenCalled();
  });

  test("processing failure shows the error card", async () => {
    api.post.mockImplementation((url) => {
      if (url === "/attendance/detect-date") return Promise.resolve({ data: { session_date: "2026-05-22" } });
      if (url === "/attendance/update") {
        return Promise.reject(apiError({ data: { text: () => Promise.resolve(JSON.stringify({ detail: "Bad tracker format" })) } }));
      }
      return Promise.reject(new Error("unexpected"));
    });
    const user = userEvent.setup();
    render(<Attendance />);
    await user.upload(screen.getByTestId("attendance-tracker-input"), xlsxFile());
    await user.upload(screen.getByTestId("attendance-teams-input"), csvFile());
    await waitFor(() => expect(screen.getByTestId("attendance-file-date")).toHaveTextContent("22 May 2026"));
    await pickProgram(user, "attendance-program-select");
    await clickWhenReady(user, "attendance-process-btn");

    await waitFor(() => expect(screen.getByTestId("attendance-error")).toBeInTheDocument());
    expect(screen.getByText("Bad tracker format")).toBeInTheDocument();
  });

  test("shows a note when session duration was capped by the schedule", async () => {
    api.post.mockImplementation((url) => {
      if (url === "/attendance/detect-date") return Promise.resolve({ data: { session_date: "2026-05-22" } });
      if (url === "/attendance/update") {
        return Promise.resolve(blobResponse({
          enrolled: 1, present: 1, absent: 0, matched: 1, session_minutes: 60, capped_by_schedule: true,
        }));
      }
      return Promise.reject(new Error("unexpected " + url));
    });
    const user = userEvent.setup();
    render(<Attendance />);
    await user.upload(screen.getByTestId("attendance-tracker-input"), xlsxFile());
    await user.upload(screen.getByTestId("attendance-teams-input"), csvFile());
    await waitFor(() => expect(screen.getByTestId("attendance-file-date")).toHaveTextContent("22 May 2026"));
    await pickProgram(user, "attendance-program-select");
    await clickWhenReady(user, "attendance-process-btn");

    await waitFor(() => expect(screen.getByTestId("attendance-capped-note")).toBeInTheDocument());
  });

  test("no capped note when duration wasn't capped", async () => {
    api.post.mockImplementation((url) => {
      if (url === "/attendance/detect-date") return Promise.resolve({ data: { session_date: "2026-05-22" } });
      if (url === "/attendance/update") {
        return Promise.resolve(blobResponse({
          enrolled: 1, present: 1, absent: 0, matched: 1, session_minutes: 60, capped_by_schedule: false,
        }));
      }
      return Promise.reject(new Error("unexpected " + url));
    });
    const user = userEvent.setup();
    render(<Attendance />);
    await user.upload(screen.getByTestId("attendance-tracker-input"), xlsxFile());
    await user.upload(screen.getByTestId("attendance-teams-input"), csvFile());
    await waitFor(() => expect(screen.getByTestId("attendance-file-date")).toHaveTextContent("22 May 2026"));
    await pickProgram(user, "attendance-program-select");
    await clickWhenReady(user, "attendance-process-btn");

    await waitFor(() => expect(screen.getByTestId("attendance-success")).toBeInTheDocument());
    expect(screen.queryByTestId("attendance-capped-note")).not.toBeInTheDocument();
  });

  test("program select is available and sends program_id when chosen", async () => {
    let capturedFormData;
    api.post.mockImplementation((url, body) => {
      if (url === "/attendance/detect-date") return Promise.resolve({ data: { session_date: "2026-05-22" } });
      if (url === "/attendance/update") {
        capturedFormData = body;
        return Promise.resolve(blobResponse({ enrolled: 1, present: 1, absent: 0, matched: 1, session_minutes: 60 }));
      }
      return Promise.reject(new Error("unexpected " + url));
    });
    const user = userEvent.setup();
    render(<Attendance />);
    await user.upload(screen.getByTestId("attendance-tracker-input"), xlsxFile());
    await user.upload(screen.getByTestId("attendance-teams-input"), csvFile());
    await waitFor(() => expect(screen.getByTestId("attendance-file-date")).toHaveTextContent("22 May 2026"));

    await pickProgram(user, "attendance-program-select");
    await clickWhenReady(user, "attendance-process-btn");
    await waitFor(() => expect(screen.getByTestId("attendance-success")).toBeInTheDocument());
    expect(capturedFormData.get("program_id")).toBe("p1");
    expect(capturedFormData.get("session_name")).toBe("Security By Design");
    expect(capturedFormData.get("session_date")).toBe("2026-05-22");
    expect(capturedFormData.get("schedule_ref")).toBe("2026-05-22|security by design");
    expect(capturedFormData.get("replace")).toBe("");
  });

  test("reset returns to the idle state after a success", async () => {
    api.post.mockImplementation((url) => {
      if (url === "/attendance/detect-date") return Promise.resolve({ data: { session_date: "2026-05-22" } });
      if (url === "/attendance/update") {
        return Promise.resolve(blobResponse({ enrolled: 1, present: 1, absent: 0, matched: 1, session_minutes: 60 }));
      }
      return Promise.reject(new Error("unexpected"));
    });
    const user = userEvent.setup();
    render(<Attendance />);
    await user.upload(screen.getByTestId("attendance-tracker-input"), xlsxFile());
    await user.upload(screen.getByTestId("attendance-teams-input"), csvFile());
    await waitFor(() => expect(screen.getByTestId("attendance-file-date")).toHaveTextContent("22 May 2026"));
    await pickProgram(user, "attendance-program-select");
    await clickWhenReady(user, "attendance-process-btn");
    await waitFor(() => expect(screen.getByTestId("attendance-success")).toBeInTheDocument());

    await user.click(screen.getByTestId("attendance-reset-btn"));
    expect(screen.getByTestId("attendance-process-btn")).toBeDisabled();
  });
});

describe("Attendance — Consolidate Multiple Days", () => {
  async function openBatchTab(user) {
    render(<Attendance />);
    await user.click(screen.getByTestId("attendance-tab-batch"));
  }

  test("adding files auto-detects each day's date", async () => {
    api.post.mockImplementation((url) => {
      if (url === "/attendance/detect-date") return Promise.resolve({ data: { session_date: "2026-05-22" } });
      return Promise.reject(new Error("unexpected"));
    });
    const user = userEvent.setup();
    await openBatchTab(user);

    await user.upload(screen.getByTestId("batch-teams-input"), [csvFile("d1.csv")]);
    await waitFor(() => expect(screen.getAllByTestId("batch-day-date")[0]).toHaveTextContent("22 May 2026"));
  });

  test("batch process succeeds and shows per-day summaries", async () => {
    api.post.mockImplementation((url) => {
      if (url === "/attendance/detect-date") return Promise.resolve({ data: { session_date: "2026-05-22" } });
      if (url === "/attendance/update-batch") {
        return Promise.resolve(blobResponse({
          sessions_processed: 1,
          days: [{ session_name: "Day 1", session_date: "2026-05-22", enrolled: 3, present: 2, absent: 1 }],
        }));
      }
      return Promise.reject(new Error("unexpected " + url));
    });
    const user = userEvent.setup();
    await openBatchTab(user);

    await user.upload(screen.getByTestId("batch-teams-input"), [csvFile("d1.csv")]);
    await waitFor(() => expect(screen.getAllByTestId("batch-day-date")[0]).toHaveTextContent("22 May 2026"));
    await user.upload(screen.getByTestId("batch-tracker-input"), xlsxFile());
    await pickProgram(user, "batch-program-select");
    await clickWhenReady(user, "batch-process-btn");

    await waitFor(() => expect(screen.getByTestId("batch-success")).toBeInTheDocument());
    expect(screen.getByTestId("batch-day-summary")).toBeInTheDocument();
  });

  test("shows a per-day note when that day's duration was capped by the schedule", async () => {
    api.post.mockImplementation((url) => {
      if (url === "/attendance/detect-date") return Promise.resolve({ data: { session_date: "2026-05-22" } });
      if (url === "/attendance/update-batch") {
        return Promise.resolve(blobResponse({
          sessions_processed: 1,
          days: [{ session_name: "Day 1", session_date: "2026-05-22", enrolled: 3, present: 2, absent: 1,
                  capped_by_schedule: true }],
        }));
      }
      return Promise.reject(new Error("unexpected " + url));
    });
    const user = userEvent.setup();
    await openBatchTab(user);
    await user.upload(screen.getByTestId("batch-teams-input"), [csvFile("d1.csv")]);
    await waitFor(() => expect(screen.getAllByTestId("batch-day-date")[0]).toHaveTextContent("22 May 2026"));
    await user.upload(screen.getByTestId("batch-tracker-input"), xlsxFile());
    await pickProgram(user, "batch-program-select");
    await clickWhenReady(user, "batch-process-btn");

    await waitFor(() => expect(screen.getByTestId("batch-day-capped-note")).toBeInTheDocument());
  });

  test("removing a day updates validity", async () => {
    api.post.mockImplementation((url) => {
      if (url === "/attendance/detect-date") return Promise.resolve({ data: { session_date: "2026-05-22" } });
      return Promise.reject(new Error("unexpected"));
    });
    const user = userEvent.setup();
    await openBatchTab(user);
    await user.upload(screen.getByTestId("batch-teams-input"), [csvFile("d1.csv")]);
    await waitFor(() => expect(screen.getByTestId("batch-day-row")).toBeInTheDocument());
    await user.click(screen.getByTestId("batch-day-remove"));
    expect(screen.queryByTestId("batch-day-row")).not.toBeInTheDocument();
  });

  test("no program selected keeps the submit button disabled", async () => {
    api.post.mockImplementation((url) => {
      if (url === "/attendance/detect-date") return Promise.resolve({ data: { session_date: "2026-05-22" } });
      return Promise.reject(new Error("unexpected"));
    });
    const user = userEvent.setup();
    await openBatchTab(user);
    await user.upload(screen.getByTestId("batch-teams-input"), [csvFile("d1.csv")]);
    await waitFor(() => expect(screen.getAllByTestId("batch-day-date")[0]).toHaveTextContent("22 May 2026"));
    await user.upload(screen.getByTestId("batch-tracker-input"), xlsxFile());

    // Everything else is filled in, but no program is selected: attendance must
    // never be processed without one, so the button stays disabled.
    expect(screen.getByTestId("batch-process-btn")).toBeDisabled();
    expect(api.post).not.toHaveBeenCalledWith("/attendance/update-batch", expect.anything(), expect.anything());
  });

  test("incomplete batch keeps the submit button disabled", async () => {
    const user = userEvent.setup();
    await openBatchTab(user);
    expect(screen.getByTestId("batch-process-btn")).toBeDisabled();
    await user.click(screen.getByTestId("batch-process-btn"));
    expect(api.post).not.toHaveBeenCalled();
  });

  test("batch processing failure shows the error card", async () => {
    api.post.mockImplementation((url) => {
      if (url === "/attendance/detect-date") return Promise.resolve({ data: { session_date: "2026-05-22" } });
      if (url === "/attendance/update-batch") {
        return Promise.reject(apiError({ data: { text: () => Promise.resolve(JSON.stringify({ detail: "Bad batch" })) } }));
      }
      return Promise.reject(new Error("unexpected " + url));
    });
    const user = userEvent.setup();
    await openBatchTab(user);
    await user.upload(screen.getByTestId("batch-teams-input"), [csvFile("d1.csv")]);
    await waitFor(() => expect(screen.getAllByTestId("batch-day-date")[0]).toHaveTextContent("22 May 2026"));
    await user.upload(screen.getByTestId("batch-tracker-input"), xlsxFile());
    await pickProgram(user, "batch-program-select");
    await clickWhenReady(user, "batch-process-btn");

    await waitFor(() => expect(screen.getByTestId("batch-error")).toBeInTheDocument());
  });

  test("feedback summary variants render for the batch success screen", async () => {
    api.post.mockImplementation((url) => {
      if (url === "/attendance/detect-date") return Promise.resolve({ data: { session_date: "2026-05-22" } });
      if (url === "/attendance/update-batch") {
        return Promise.resolve(blobResponse({
          sessions_processed: 1,
          days: [{ session_name: "Day 1", session_date: "2026-05-22", enrolled: 3, present: 2, absent: 1 }],
          feedback: { sheet_found: true, added: 2, skipped_existing_dates: 1, unmatched_rows: 1, unmatched_dates: ["2026-05-23"] },
        }));
      }
      return Promise.reject(new Error("unexpected " + url));
    });
    const user = userEvent.setup();
    await openBatchTab(user);
    await user.upload(screen.getByTestId("batch-teams-input"), [csvFile("d1.csv")]);
    await waitFor(() => expect(screen.getAllByTestId("batch-day-date")[0]).toHaveTextContent("22 May 2026"));
    await user.upload(screen.getByTestId("batch-tracker-input"), xlsxFile());
    await user.upload(screen.getByTestId("batch-feedback-input"), xlsxFile("feedback.xlsx"));

    await pickProgram(user, "batch-program-select");
    await clickWhenReady(user, "batch-process-btn");
    await waitFor(() => expect(screen.getByTestId("batch-feedback-summary")).toBeInTheDocument());
    expect(screen.getByText(/No schedule found for/)).toBeInTheDocument();
  });
});

describe("Attendance — Feedback Only", () => {
  async function openFeedbackTab(user) {
    render(<Attendance />);
    await user.click(screen.getByTestId("attendance-tab-feedback"));
  }

  test("submit stays disabled until tracker, feedback and program are all set", async () => {
    const user = userEvent.setup();
    await openFeedbackTab(user);

    expect(screen.getByTestId("feedback-process-btn")).toBeDisabled();
    await user.upload(screen.getByTestId("feedback-tracker-input"), xlsxFile());
    await user.upload(screen.getByTestId("feedback-feedback-input"), xlsxFile("feedback.xlsx"));
    expect(screen.getByTestId("feedback-process-btn")).toBeDisabled(); // program still missing

    await pickProgram(user, "feedback-program-select");
    expect(screen.getByTestId("feedback-process-btn")).toBeEnabled();
  });

  test("consolidates feedback without any Teams file and shows the summary", async () => {
    api.post.mockImplementation((url) => {
      if (url === "/attendance/feedback-only") {
        return Promise.resolve(blobResponse(
          { feedback: { sheet_found: true, added: 3, skipped_existing_dates: 1, unmatched_rows: 0, unmatched_dates: [] } },
          "Tracker_7thSep.xlsx",
        ));
      }
      return Promise.reject(new Error("unexpected " + url));
    });
    const user = userEvent.setup();
    await openFeedbackTab(user);

    await user.upload(screen.getByTestId("feedback-tracker-input"), xlsxFile());
    await user.upload(screen.getByTestId("feedback-feedback-input"), xlsxFile("feedback.xlsx"));
    await pickProgram(user, "feedback-program-select");
    await user.click(screen.getByTestId("feedback-process-btn"));

    await waitFor(() => expect(screen.getByTestId("feedback-success")).toBeInTheDocument());
    expect(screen.getByTestId("feedback-only-summary")).toHaveTextContent("3");
    expect(screen.getByTestId("feedback-download-btn")).toHaveTextContent("Tracker_7thSep.xlsx");

    const call = api.post.mock.calls.find(([u]) => u === "/attendance/feedback-only");
    expect(call[2].responseType).toBe("blob");
  });

  test("processing failure shows the error card", async () => {
    api.post.mockRejectedValue(
      apiError({ data: { text: () => Promise.resolve(JSON.stringify({ detail: "Bad feedback file" })) } }));
    const user = userEvent.setup();
    await openFeedbackTab(user);

    await user.upload(screen.getByTestId("feedback-tracker-input"), xlsxFile());
    await user.upload(screen.getByTestId("feedback-feedback-input"), xlsxFile("feedback.xlsx"));
    await pickProgram(user, "feedback-program-select");
    await user.click(screen.getByTestId("feedback-process-btn"));

    await waitFor(() => expect(screen.getByTestId("feedback-error")).toBeInTheDocument());
    expect(screen.getByText("Bad feedback file")).toBeInTheDocument();
  });
});

describe("Attendance — needs-review list", () => {
  test("single session shows enrolled people held back for a first-name-only resemblance", async () => {
    api.post.mockImplementation((url) => {
      if (url === "/attendance/detect-date") return Promise.resolve({ data: { session_date: "2026-10-07" } });
      if (url === "/attendance/update") {
        return Promise.resolve(blobResponse({
          enrolled: 2, present: 1, absent: 1, matched: 1, session_minutes: 195, absent_names: ["Shubham Gangurde"],
          needs_review: [{ name: "Shubham Gangurde", candidate: "Some Other Shubham" }],
        }));
      }
      return Promise.reject(new Error("unexpected " + url));
    });
    const user = userEvent.setup();
    render(<Attendance />);
    await user.upload(screen.getByTestId("attendance-tracker-input"), xlsxFile());
    await user.upload(screen.getByTestId("attendance-teams-input"), csvFile());
    await waitFor(() => expect(screen.getByTestId("attendance-file-date")).toHaveTextContent("07 Oct 2026"));
    await pickProgram(user, "attendance-program-select");
    await clickWhenReady(user, "attendance-process-btn");
    const box = await screen.findByTestId("attendance-needs-review");
    expect(box).toHaveTextContent("Shubham Gangurde");
    expect(box).toHaveTextContent("Some Other Shubham");
  });

  test("no needs-review box when nothing was held back", async () => {
    api.post.mockImplementation((url) => {
      if (url === "/attendance/detect-date") return Promise.resolve({ data: { session_date: "2026-10-07" } });
      return Promise.resolve(blobResponse({ enrolled: 1, present: 1, absent: 0, matched: 1, session_minutes: 60, needs_review: [] }));
    });
    const user = userEvent.setup();
    render(<Attendance />);
    await user.upload(screen.getByTestId("attendance-tracker-input"), xlsxFile());
    await user.upload(screen.getByTestId("attendance-teams-input"), csvFile());
    await waitFor(() => expect(screen.getByTestId("attendance-file-date")).toHaveTextContent("07 Oct 2026"));
    await pickProgram(user, "attendance-program-select");
    await clickWhenReady(user, "attendance-process-btn");
    await screen.findByTestId("attendance-success");
    expect(screen.queryByTestId("attendance-needs-review")).not.toBeInTheDocument();
  });
});

describe("Attendance — program and schedule are compulsory", () => {
  const SECTIONS = [
    ["Single Session", null, "attendance-program-select"],
    ["Consolidate Multiple Days", "attendance-tab-batch", "batch-program-select"],
    ["Feedback Only", "attendance-tab-feedback", "feedback-program-select"],
    ["Nuveda", "attendance-platform-nuveda", "nuveda-program-select"],
  ];

  test.each(SECTIONS)("%s asks for the schedule when the program has none", async (_, tab, select) => {
    const user = userEvent.setup();
    render(<Attendance />);
    if (tab) await user.click(screen.getByTestId(tab));
    await pickProgram(user, select, "No Schedule Prog");
    expect(await screen.findByTestId("program-needs-schedule")).toHaveTextContent("No Schedule Prog has no schedule yet");
    expect(screen.getByTestId("program-upload-schedule-link")).toHaveAttribute("href", "/programs?program=p2");
  });

  test("single session: blocked without a program or schedule, unblocked once the schedule is uploaded", async () => {
    api.post.mockResolvedValue({ data: { session_date: "2026-05-22" } });
    const user = userEvent.setup();
    render(<Attendance />);
    await user.upload(screen.getByTestId("attendance-tracker-input"), xlsxFile());
    await user.upload(screen.getByTestId("attendance-teams-input"), csvFile());
    await waitFor(() => expect(screen.getByTestId("attendance-file-date")).toHaveTextContent("22 May 2026"));
    expect(screen.getByTestId("attendance-process-btn")).toBeDisabled();

    await pickProgram(user, "attendance-program-select", "No Schedule Prog");
    expect(screen.getByTestId("attendance-process-btn")).toBeDisabled();

    // Coming back from the tab where the schedule was uploaded re-checks by itself.
    mockGet({ programs: [{ ...PROGRAMS[1], has_schedule: true }] });
    act(() => { window.dispatchEvent(new Event("focus")); });
    await waitFor(() => expect(screen.getByTestId("attendance-process-btn")).toBeEnabled());
    expect(screen.queryByTestId("program-needs-schedule")).not.toBeInTheDocument();
  });

  test("a failed program list says so and can be retried", async () => {
    api.get.mockRejectedValueOnce(new Error("down"));
    const user = userEvent.setup();
    render(<Attendance />);
    const box = await screen.findByTestId("program-load-error");
    await user.click(within(box).getByRole("button", { name: /try again/i }));
    await waitFor(() => expect(screen.queryByTestId("program-load-error")).not.toBeInTheDocument());
    await pickProgram(user, "attendance-program-select");
  });
});

describe("Attendance — matching the file to the schedule", () => {
  async function openWith({ fileDate = "2026-05-22", sessions, programs } = {}) {
    mockGet({ sessions, programs });
    api.post.mockImplementation((url) => Promise.resolve(url === "/attendance/detect-date"
      ? { data: { session_date: fileDate } }
      : blobResponse({ enrolled: 1, present: 1, absent: 0, matched: 1, session_minutes: 60 })));
    const user = userEvent.setup();
    render(<Attendance />);
    await user.upload(screen.getByTestId("attendance-tracker-input"), xlsxFile());
    await user.upload(screen.getByTestId("attendance-teams-input"), csvFile());
    await pickProgram(user, "attendance-program-select");
    await waitFor(() => expect(screen.getByTestId("attendance-session-select")).toBeEnabled());
    return user;
  }
  const sent = () => api.post.mock.calls.find(([u]) => u === "/attendance/update")[1];
  async function choose(user, name) {
    await user.click(screen.getByTestId("attendance-session-select"));
    await user.click(await screen.findByRole("option", { name }));
  }

  test("a different date has to be settled before processing, and moving sends the file's date", async () => {
    const user = await openWith({ fileDate: "2026-05-24" });
    expect(screen.getByTestId("attendance-no-guess")).toHaveTextContent("Nothing is on the schedule for 24 May 2026");
    await choose(user, /Cloud Basics/);
    expect(screen.getByTestId("attendance-mismatch")).toHaveTextContent("23 May 2026");
    expect(screen.getByTestId("attendance-process-btn")).toBeDisabled();
    await user.click(screen.getByTestId("attendance-date-file"));
    await clickWhenReady(user, "attendance-process-btn");
    await screen.findByTestId("attendance-success");
    expect(sent().get("session_date")).toBe("2026-05-24");
    expect(sent().get("schedule_ref")).toBe("2026-05-23|cloud basics");
  });

  test("the file's date can be called wrong instead", async () => {
    const user = await openWith({ fileDate: "2026-05-24" });
    await choose(user, /Cloud Basics/);
    await user.click(screen.getByTestId("attendance-date-schedule"));
    await clickWhenReady(user, "attendance-process-btn");
    await screen.findByTestId("attendance-success");
    expect(sent().get("session_date")).toBe("2026-05-23");
  });

  test("attendance that's already saved needs the replace tick", async () => {
    const user = await openWith({ sessions: [scheduled("2026-05-22", "Security By Design",
      { state: "recorded", saved: { present: 8, enrolled: 10, saved_by: "Asha" } })] });
    expect(screen.getByTestId("attendance-saved")).toHaveTextContent("8 of 10 present, saved by Asha");
    expect(screen.getByTestId("attendance-process-btn")).toBeDisabled();
    await user.click(screen.getByTestId("attendance-replace"));
    await clickWhenReady(user, "attendance-process-btn");
    await screen.findByTestId("attendance-success");
    expect(sent().get("replace")).toBe("1");
  });

  test("running the same file again after saving needs the replace tick, worded as a re-run", async () => {
    const user = await openWith();
    // Saving changes what the next load returns.
    mockGet({ sessions: [scheduled("2026-05-22", "Security By Design",
      { state: "recorded", saved: { present: 1, enrolled: 1, saved_by: "You" } })] });
    await clickWhenReady(user, "attendance-process-btn");
    await screen.findByTestId("attendance-success");
    expect(await screen.findByTestId("attendance-saved")).toHaveTextContent("This file is saved. To run it again");
    expect(screen.getByTestId("attendance-process-btn")).toBeDisabled();
    await user.click(screen.getByTestId("attendance-replace"));
    expect(screen.getByTestId("attendance-process-btn")).toBeEnabled();
  });

  test("a session without a module name asks for one", async () => {
    const user = await openWith({ sessions: [scheduled("2026-05-22", "")] });
    expect(screen.getByTestId("attendance-process-btn")).toBeDisabled();
    await user.type(screen.getByTestId("attendance-session-name"), "Module 4");
    await clickWhenReady(user, "attendance-process-btn");
    await screen.findByTestId("attendance-success");
    expect(sent().get("session_name")).toBe("Module 4");
  });

  test("a session that isn't on the schedule can still be saved", async () => {
    const user = await openWith();
    await choose(user, "Not on the schedule");
    expect(screen.getByTestId("attendance-session-date")).toHaveValue("2026-05-22");
    await user.type(screen.getByTestId("attendance-session-name"), "Doubt clearing");
    await clickWhenReady(user, "attendance-process-btn");
    await screen.findByTestId("attendance-success");
    expect(sent().get("schedule_ref")).toBe("extra");
  });

  test("the cut-off starts at the program's own", async () => {
    await openWith({ programs: [{ ...PROGRAMS[0], attendance_threshold: 80 }] });
    expect(screen.getByTestId("attendance-threshold-value")).toHaveTextContent("80%");
    expect(screen.queryByTestId("attendance-threshold-keep")).not.toBeInTheDocument();
  });

  test("only the person's own programs are offered", async () => {
    mockGet({ programs: [{ ...PROGRAMS[0], mine: false }, { id: "p3", name: "My Prog", has_schedule: true, mine: true }] });
    const user = userEvent.setup();
    render(<Attendance />);
    await user.click(screen.getByTestId("attendance-program-select"));
    expect((await screen.findAllByRole("option")).map((o) => o.textContent)).toEqual(["My Prog"]);
  });

  test("programs of the same name are told apart by client", async () => {
    mockGet({ programs: [{ ...PROGRAMS[0], client: "Acme" }, { ...PROGRAMS[0], id: "p9", client: "Globex" }, { id: "p3", name: "No Client Prog", client: "", has_schedule: true }] });
    const user = userEvent.setup();
    render(<Attendance />);
    await user.click(screen.getByTestId("attendance-program-select"));
    expect((await screen.findAllByRole("option")).map((o) => o.textContent)).toEqual(["Prog - Acme", "Prog - Globex", "No Client Prog"]);
    await user.click(screen.getByRole("option", { name: "Prog - Globex" }));
    expect(screen.getByTestId("attendance-program-select")).toHaveTextContent("Prog - Globex");
    await waitFor(() => expect(api.get).toHaveBeenCalledWith("/programs/p9/attendance-sessions"));
  });

  test("a failed run keeps the files and choices", async () => {
    const user = await openWith();
    api.post.mockRejectedValue(apiError({ data: { text: () => Promise.resolve(JSON.stringify({ detail: "Bad file" })) } }));
    await clickWhenReady(user, "attendance-process-btn");
    await user.click(within(await screen.findByTestId("attendance-error")).getByRole("button", { name: /try again/i }));
    expect(screen.getByTestId("attendance-session-select")).toHaveTextContent("Security By Design");
    expect(screen.getByTestId("attendance-process-btn")).toBeEnabled();
  });

  test("two files for one session are stopped", async () => {
    mockGet({ sessions: [SESSIONS[0]] });
    api.post.mockResolvedValue({ data: { session_date: "2026-05-22" } });
    const user = userEvent.setup();
    render(<Attendance />);
    await user.click(screen.getByTestId("attendance-tab-batch"));
    await user.upload(screen.getByTestId("batch-tracker-input"), xlsxFile());
    await user.upload(screen.getByTestId("batch-teams-input"), [csvFile("a.csv"), csvFile("b.csv")]);
    await pickProgram(user, "batch-program-select");
    await waitFor(() => expect(screen.getAllByTestId("batch-day-session-select")[1]).toBeEnabled());
    await user.click(screen.getAllByTestId("batch-day-session-select")[1]);
    await user.click(await screen.findByRole("option", { name: /Security By Design/ }));
    await user.click(screen.getAllByTestId("batch-day-session-select")[0]);
    await user.click(await screen.findByRole("option", { name: /Security By Design/ }));
    expect(screen.getAllByTestId("batch-day-duplicate")).toHaveLength(2);
    expect(screen.getByTestId("batch-process-btn")).toBeDisabled();
  });
});
