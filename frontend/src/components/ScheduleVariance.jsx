import { CalendarClock } from "lucide-react";
import { varianceLabel, varianceTone, endSlipLabel } from "@/lib/variance";

const TONES = {
  late: "bg-red-50 text-red-700 border-red-200",
  early: "bg-sky-50 text-sky-700 border-sky-200",
  ok: "bg-emerald-50 text-emerald-700 border-emerald-200",
  none: "bg-slate-50 text-slate-400 border-slate-200",
};

// One session's variance against its planned date.
export function VarianceBadge({ days, testid = "session-variance" }) {
  const tone = varianceTone(days);
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium ${TONES[tone]}`}
      data-testid={testid}
      data-tone={tone}
    >
      <CalendarClock className="h-3 w-3" />
      {varianceLabel(days)}
    </span>
  );
}

// The program as a whole, for the program card: how much later it now finishes than planned.
export function EndSlipBadge({ variance, testid }) {
  if (!variance || !variance.tracked) return null;
  const label = endSlipLabel(variance.end_slip_days);
  if (!label) return null;
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs font-medium ${TONES[varianceTone(variance.end_slip_days)]}`}
      data-testid={testid}
      title={`${variance.delayed} of ${variance.tracked} tracked session(s) running late`}
    >
      <CalendarClock className="h-3 w-3" />
      {label}
    </span>
  );
}

function Stat({ label, value, tone, testid }) {
  return (
    <div className={`rounded-md border px-3 py-2 ${tone ? TONES[tone] : "border-slate-200 bg-white"}`} data-testid={testid}>
      <div className="text-[11px] uppercase tracking-wide text-slate-500">{label}</div>
      <div className="font-mono-data text-lg font-semibold">{value}</div>
    </div>
  );
}

// The "Schedule Variance" section of the program drawer.
export default function ScheduleVariance({ variance }) {
  if (!variance) return null;
  if (!variance.tracked) {
    return (
      <div className="rounded-md border border-dashed p-4 text-sm text-slate-500" data-testid="variance-empty">
        No planned dates yet, so there&apos;s nothing to compare against. Upload a schedule with a
        Planned Date column, or set a planned date on a session below.
      </div>
    );
  }
  const slip = variance.end_slip_days;
  return (
    <div data-testid="schedule-variance">
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        <Stat label="Program end" value={varianceLabel(slip)} tone={varianceTone(slip)} testid="variance-end-slip" />
        <Stat label="Running late" value={variance.delayed} tone={variance.delayed ? "late" : undefined} testid="variance-delayed" />
        <Stat label="On plan" value={variance.on_plan} testid="variance-on-plan" />
        <Stat label="Earlier than plan" value={variance.ahead} testid="variance-ahead" />
        <Stat label="Biggest delay" value={`${variance.max_delay_days} d`} testid="variance-max" />
        <Stat label="Average delay" value={`${variance.avg_delay_days} d`} testid="variance-avg" />
        <Stat label="Tracked" value={`${variance.tracked} / ${variance.sessions}`} testid="variance-tracked" />
      </div>
      <p className="mt-2 text-xs text-slate-500">
        Variance = actual date − planned date, in calendar days (+ = late). Program end compares the
        last session with the last planned date. Both update by themselves whenever a session&apos;s
        date changes. Cancelled sessions are left out
        {variance.untracked ? `; ${variance.untracked} session(s) have no planned date` : ""}.
      </p>
    </div>
  );
}
