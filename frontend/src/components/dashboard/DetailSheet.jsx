import { useState } from "react";
import { Link } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { fmtDate } from "@/lib/dates";
import { KINDS, hasAttendance, kindOf, presentPct } from "@/lib/dashboard";
import { programLabel } from "@/lib/programs";
import { sessionStatus } from "@/lib/sessions";

const q = encodeURIComponent;

function SessionRow({ s, program, showProgram, role }) {
  const [label, tone] = sessionStatus(s);
  const [year, month] = s.date.split("-").map(Number);
  return (
    <li className="flex items-start gap-3 border-b py-2.5 text-sm last:border-0" data-testid="sheet-session">
      <span className="w-20 shrink-0 text-xs leading-5 text-muted-foreground">{fmtDate(s.date)}<span className="block">{s.start_time}</span></span>
      <span className="min-w-0 flex-1">
        <span className="block font-medium text-foreground">{s.module || (role === "viewer" ? "Session" : "No module name")}</span>
        {showProgram && <span className="block text-xs text-muted-foreground">{programLabel(program)}</span>}
        <span className="block text-xs text-muted-foreground">
          {[s.mentors.join(", "), hasAttendance(s) && `${s.present} of ${s.enrolled} present (${presentPct(s)}%)`].filter(Boolean).join(" · ")}
        </span>
      </span>
      <span className="shrink-0 text-right">
        <span className={`block text-xs font-medium ${tone}`}>{label}</span>
        {role !== "viewer" && s.state === "missing" && s.bucket === "pending" && (
          <Link className="text-xs font-medium text-blue-700 hover:underline" to={`/attendance?program=${q(s.program_id)}&session=${q(s.ref)}`}>Add attendance</Link>
        )}
        {role === "admin" && s.bucket === "checking" && (
          <Link className="text-xs font-medium text-blue-700 hover:underline" to={`/all-programs?month=${month}&year=${year}&tab=checking`}>Decide</Link>
        )}
      </span>
    </li>
  );
}

function Clashes({ clashes }) {
  return (
    <ul>
      {clashes.map((c, i) => (
        <li key={`${c.date}-${c.mentor}-${i}`} className="border-b py-3 text-sm last:border-0" data-testid="sheet-clash">
          <span className="font-medium text-foreground">{c.mentor || "A mentor"}</span> <span className="text-xs text-muted-foreground">{fmtDate(c.date)}</span>
          {c.program_a && <><span className="mt-1 block text-xs text-muted-foreground">{c.time_a}: {c.program_a}</span><span className="block text-xs text-muted-foreground">{c.time_b}: {c.program_b}</span></>}
        </li>
      ))}
    </ul>
  );
}

// What's behind a number, a bar or a program on the dashboard.
// view: { title, note, sessions, kind (which ones to start on), clashes, program }
export default function DetailSheet({ view, programs, role, onClose }) {
  const [kind, setKind] = useState(view.kind || "all");
  const sessions = view.sessions || [];
  const kinds = KINDS.map((k) => ({ ...k, n: sessions.filter((s) => kindOf(s) === k.id).length })).filter((k) => k.n > 0);
  const shown = kind === "all" ? sessions : sessions.filter((s) => kindOf(s) === kind);
  const canOpen = role !== "viewer";
  return (
    <Sheet open onOpenChange={(o) => !o && onClose()}>
      <SheetContent className="flex w-full flex-col gap-0 p-0 sm:max-w-xl" data-testid="detail-sheet">
        <SheetHeader className="space-y-1 border-b px-6 py-5 text-left">
          <SheetTitle className="pr-6 font-display">{view.title}</SheetTitle>
          <SheetDescription>{view.note}</SheetDescription>
          {kinds.length > 1 && (
            <div className="flex flex-wrap gap-1 pt-2" role="group" aria-label="Show">
              {[{ id: "all", label: "All", n: sessions.length }, ...kinds].map((k) => (
                <button key={k.id} type="button" onClick={() => setKind(k.id)} aria-pressed={kind === k.id} data-testid={`sheet-show-${k.id}`}
                  className={`rounded-md border px-2.5 py-1 text-xs font-medium transition-colors ${kind === k.id ? "border-primary bg-primary text-white" : "text-muted-foreground hover:border-primary hover:text-foreground"}`}>
                  {k.label} {k.n}
                </button>
              ))}
            </div>
          )}
        </SheetHeader>
        <div className="flex-1 overflow-y-auto px-6 py-2">
          {view.clashes ? <Clashes clashes={view.clashes} /> : (
            <ul>{shown.map((s) => <SessionRow key={`${s.program_id}-${s.ref}`} s={s} program={programs[s.program_id]} showProgram={!view.program} role={role} />)}</ul>
          )}
          {!view.clashes && shown.length === 0 && <p className="py-12 text-center text-sm text-muted-foreground">No sessions here.</p>}
        </div>
        {canOpen && (view.program || view.clashes) && (
          <div className="flex flex-wrap gap-2 border-t px-6 py-4">
            {view.clashes && <Button asChild size="sm"><Link to="/calendar">Open the calendar</Link></Button>}
            {view.program && (
              <>
                <Button asChild size="sm"><Link to={`/programs?program=${q(view.program.id)}`}>Open program</Link></Button>
                <Button asChild size="sm" variant="outline"><Link to={`/attendance?program=${q(view.program.id)}`}>Attendance</Link></Button>
                <Button asChild size="sm" variant="outline"><Link to={`/sow?program=${q(view.program.id)}`}>SOW</Link></Button>
              </>
            )}
          </div>
        )}
      </SheetContent>
    </Sheet>
  );
}
