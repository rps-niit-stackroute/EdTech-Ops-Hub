import { render, screen } from "@testing-library/react";
import ScheduleVariance, { VarianceBadge, EndSlipBadge } from "./ScheduleVariance";

const SUMMARY = {
  sessions: 36, tracked: 34, untracked: 2, on_plan: 6, delayed: 28, ahead: 0,
  max_delay_days: 38, avg_delay_days: 13.4, end_slip_days: 15,
};

test("shows the program-level variance figures", () => {
  render(<ScheduleVariance variance={SUMMARY} />);
  expect(screen.getByTestId("variance-end-slip")).toHaveTextContent("15 days late");
  expect(screen.getByTestId("variance-delayed")).toHaveTextContent("28");
  expect(screen.getByTestId("variance-on-plan")).toHaveTextContent("6");
  expect(screen.getByTestId("variance-max")).toHaveTextContent("38 d");
  expect(screen.getByTestId("variance-avg")).toHaveTextContent("13.4 d");
  expect(screen.getByTestId("variance-tracked")).toHaveTextContent("34 / 36");
  expect(screen.getByText(/2 session\(s\) have no planned date/)).toBeInTheDocument();
});

test("explains itself when nothing has a planned date", () => {
  render(<ScheduleVariance variance={{ ...SUMMARY, tracked: 0, end_slip_days: null }} />);
  expect(screen.getByTestId("variance-empty")).toHaveTextContent(/No planned dates yet/);
});

test("renders nothing without a summary", () => {
  const { container } = render(<ScheduleVariance variance={undefined} />);
  expect(container).toBeEmptyDOMElement();
});

test("session badge", () => {
  render(<VarianceBadge days={3} />);
  expect(screen.getByTestId("session-variance")).toHaveTextContent("3 days late");
  expect(screen.getByTestId("session-variance")).toHaveAttribute("data-tone", "late");
});

test("program card badge only appears once something is tracked", () => {
  const { rerender } = render(<EndSlipBadge variance={SUMMARY} testid="slip" />);
  expect(screen.getByTestId("slip")).toHaveTextContent("Ending 15 days late");
  rerender(<EndSlipBadge variance={{ ...SUMMARY, tracked: 0 }} testid="slip" />);
  expect(screen.queryByTestId("slip")).toBeNull();
});
