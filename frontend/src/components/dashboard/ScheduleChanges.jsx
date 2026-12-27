import { useState } from "react";
import { Link } from "react-router-dom";
import { fmtDate } from "@/lib/dates";
import { Ban, ChevronDown, History } from "lucide-react";

const when = (s) => (s?.date ? `${fmtDate(s.date, { day: "numeric", month: "short" })}${s.start_time ? `, ${s.start_time}–${s.end_time || ""}` : ""}` : "no date");

function describe(c) {
  if (c.change_type === "cancelled") return `Cancelled, was ${when(c.before)}`;
  if (c.change_type === "removed") return `Removed, was ${when(c.before)}`;
  const [a, b] = [c.before?.duration, c.after?.duration];
  return `${when(c.before)} → ${when(c.after)}${a != null && b != null && a !== b ? ` (${a}h → ${b}h)` : ""}`;
}

function ago(iso) {
  const days = Math.floor((Date.now() - new Date(iso).getTime()) / 86400000);
  if (days <= 0) return "today";
  return days === 1 ? "yesterday" : `${days} days ago`;
}

// Cancelling a session shrinks a SOW, which is easy to miss, so those come first and in red.
export default function ScheduleChanges({ changes, canOpen }) {
  const [open, setOpen] = useState(false);
  if (changes.length === 0) return null;
  const cancelled = changes.filter((c) => c.change_type === "cancelled");
  const other = changes.length - cancelled.length;
  const Icon = cancelled.length ? Ban : History;
  const summary = [
    cancelled.length && `${cancelled.length} session${cancelled.length === 1 ? "" : "s"} cancelled`,
    other && `${other} other schedule change${other === 1 ? "" : "s"}`,
  ].filter(Boolean).join(" and ");
  return (
    <section className={`rounded-md border ${cancelled.length ? "border-red-200 bg-red-50" : "border-amber-200 bg-amber-50"}`} data-testid="dashboard-changes">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2.5 text-sm">
        <Icon className={`h-4 w-4 shrink-0 ${cancelled.length ? "text-red-700" : "text-amber-700"}`} />
        <span className="font-medium text-slate-900">{summary} in the last 7 days</span>
        {canOpen && cancelled.length > 0 && <Link to="/sow" className="text-xs font-medium text-blue-700 hover:underline">Review SOW impact</Link>}
        <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} data-testid="changes-toggle" className="ml-auto inline-flex items-center gap-1 text-xs font-medium text-slate-700 hover:text-slate-900">
          {open ? "Hide" : "See them"} <ChevronDown className={`h-3.5 w-3.5 transition-transform ${open ? "rotate-180" : ""}`} />
        </button>
      </div>
      {open && (
        <ul className="max-h-56 space-y-1 overflow-y-auto px-4 pb-3 text-xs">
          {[...cancelled, ...changes.filter((c) => c.change_type !== "cancelled")].map((c) => (
            <li key={c.id} className="flex items-baseline justify-between gap-3" data-testid="change-row">
              <span className="min-w-0 text-slate-700"><span className="font-medium text-slate-900">{c.program_name}{c.topic ? `, ${c.topic}` : ""}:</span> {describe(c)}</span>
              <span className="shrink-0 text-slate-500">{ago(c.changed_at)}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
