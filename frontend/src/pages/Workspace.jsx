import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "@/lib/api";
import { fmtDate } from "@/lib/dates";
import { errorText } from "@/lib/errors";
import { toast } from "sonner";
import NotesPanel from "@/components/NotesPanel";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { AlertCircle, CalendarX2, CheckCircle2, ClipboardCheck, Loader2, ReceiptText } from "lucide-react";

const REASONS = ["Kick-off", "Info session", "Introspect", "Self-study", "Internal session"];

const GROUPS = [
  { id: "attendance", label: "Attendance", kinds: ["attendance", "extra"] },
  { id: "gap", label: "Schedule", kinds: ["gap"] },
  { id: "sow", label: "SOW", kinds: ["sow"] },
];

function daysAgo(n) {
  return n === 1 ? "yesterday" : `${n} days ago`;
}

function describe(t) {
  if (t.kind === "attendance") {
    return { icon: ClipboardCheck, title: `Attendance for ${t.module || "a session with no module name"}`,
      detail: `${fmtDate(t.date)}, ${daysAgo(t.days)}` };
  }
  if (t.kind === "extra") {
    return { icon: AlertCircle, title: `${t.module} isn't on the schedule`,
      detail: `Attendance is saved for ${fmtDate(t.date)}. Add the session to the schedule, or leave it for an administrator to decide.` };
  }
  if (t.kind === "gap") {
    return { icon: CalendarX2, title: `No ${t.missing.join(" or ")} on the schedule${t.module ? ` for ${t.module}` : ""}`,
      detail: `Session on ${fmtDate(t.date)}` };
  }
  const text = {
    not_done: "hasn't been downloaded yet", partial: "is missing some mentors", changed: "needs downloading again",
  }[t.state];
  return { icon: ReceiptText, title: `${t.month_label} SOW ${text}`,
    detail: t.state === "changed" ? "The schedule changed after it was downloaded." : "The month is over." };
}

function TodoRow({ t, onNotNeeded }) {
  const { icon: Icon, title, detail } = describe(t);
  const program = encodeURIComponent(t.program_id);
  return (
    <li className="flex flex-wrap items-center gap-3 px-5 py-3.5" data-testid="todo-row" data-kind={t.kind}>
      <Icon className={`h-4 w-4 shrink-0 ${t.late ? "text-red-600" : "text-slate-400"}`} />
      <div className="min-w-[10rem] flex-1">
        <div className="flex flex-wrap items-center gap-2 text-sm font-medium text-slate-900">
          {title}
          {t.late && <span className="rounded bg-red-50 px-1.5 py-0.5 text-[11px] font-semibold text-red-700" data-testid="todo-late">Late</span>}
        </div>
        <p className="mt-0.5 text-xs text-slate-500">{t.program_name} · {detail}</p>
      </div>
      <div className="flex gap-2">
        {t.kind === "attendance" && (
          <>
            <Button size="sm" variant="ghost" className="h-8 text-xs" onClick={() => onNotNeeded(t)} data-testid="todo-not-needed">Not needed</Button>
            <Button asChild size="sm" className="h-8 text-xs">
              <Link to={`/attendance?program=${program}&session=${encodeURIComponent(t.ref)}`}>Add attendance</Link>
            </Button>
          </>
        )}
        {(t.kind === "gap" || t.kind === "extra") && (
          <Button asChild size="sm" variant="outline" className="h-8 text-xs"><Link to={`/programs?program=${program}`}>Open schedule</Link></Button>
        )}
        {t.kind === "sow" && (
          <Button asChild size="sm" variant="outline" className="h-8 text-xs">
            <Link to={`/sow?program=${program}&month=${t.month}&year=${t.year}`}>Open SOW</Link>
          </Button>
        )}
      </div>
    </li>
  );
}

function NotNeededDialog({ todo, onClose, onSave }) {
  const [reason, setReason] = useState(todo.label && REASONS.includes(todo.label) ? todo.label : "");
  const [saving, setSaving] = useState(false);
  const save = async () => { setSaving(true); await onSave(todo, reason); setSaving(false); };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent data-testid="not-needed-dialog">
        <DialogHeader>
          <DialogTitle>Attendance not needed?</DialogTitle>
          <DialogDescription>
            {todo.module || "This session"}, {fmtDate(todo.date)}. The reminder stops, and an administrator decides whether the
            session counts for the month.
          </DialogDescription>
        </DialogHeader>
        <div className="flex flex-wrap gap-1.5">
          {REASONS.map((r) => (
            <button key={r} type="button" onClick={() => setReason(r)} aria-pressed={reason === r}
              className={`rounded-md border px-2.5 py-1 text-xs ${reason === r ? "border-primary bg-primary text-white" : "border-slate-200 text-slate-600 hover:border-slate-400"}`}>
              {r}
            </button>
          ))}
        </div>
        <Input placeholder="Reason" aria-label="Reason" maxLength={200} value={reason} onChange={(e) => setReason(e.target.value)} data-testid="not-needed-reason" />
        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
          <Button disabled={!reason.trim() || saving} onClick={save} data-testid="not-needed-save">
            {saving && <Loader2 className="mr-2 h-4 w-4 animate-spin" />} Stop the reminder
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

export default function Workspace() {
  const [data, setData] = useState(null);
  const [failed, setFailed] = useState(false);
  const [show, setShow] = useState("all");
  const [notNeeded, setNotNeeded] = useState(null);

  const load = useCallback(() => api.get("/workspace")
    .then((r) => { setData(r.data); setFailed(false); window.dispatchEvent(new Event("workspace-changed")); })
    .catch((err) => { console.error("Failed to load the workspace", err); setFailed(true); }), []);
  useEffect(() => { load(); }, [load]);

  const mark = async (t, reason, undo = false) => {
    try {
      await api.post(`/programs/${t.program_id}/attendance-not-needed`, { ref: t.ref, reason, undo });
      setNotNeeded(null);
      if (undo) toast.success("The reminder is back.");
      else toast.success("Reminder stopped.", { action: { label: "Undo", onClick: () => mark(t, "", true) } });
      await load();
    } catch (e) {
      toast.error(errorText(e, "Couldn't save that."));
    }
  };

  if (failed && !data) {
    return (
      <Card className="flex flex-col items-center rounded-md border-dashed py-16 text-center" data-testid="workspace-error">
        <p className="text-sm text-slate-600">Couldn&apos;t load your workspace.</p>
        <Button className="mt-3" variant="outline" onClick={load}>Try again</Button>
      </Card>
    );
  }
  if (!data) return <div className="flex h-48 items-center justify-center"><Loader2 className="h-6 w-6 animate-spin text-slate-400" /></div>;

  const { todos, programs, today, start_date: start } = data;
  const count = (g) => todos.filter((t) => g.kinds.includes(t.kind)).length;
  const group = GROUPS.find((g) => g.id === show);
  const visible = group ? todos.filter((t) => group.kinds.includes(t.kind)) : todos;

  return (
    <div data-testid="workspace-page">
      <header className="mb-8">
        <h1 className="font-display text-4xl font-bold tracking-tight text-slate-900">My Workspace</h1>
        <p className="mt-1 text-sm text-slate-500">What your programs need from you, and your own notes.</p>
      </header>

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-3">
        <div className="space-y-6 xl:col-span-2">
          <Card className="rounded-md border-slate-200" data-testid="todo-card">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-5 py-4">
              <h2 className="font-display text-lg font-bold text-slate-900">To do <span className="font-mono-data text-sm text-slate-500">{todos.length}</span></h2>
              {todos.length > 0 && (
                <div className="flex flex-wrap gap-1" role="group" aria-label="Show">
                  {[{ id: "all", label: "All", n: todos.length }, ...GROUPS.map((g) => ({ ...g, n: count(g) }))].map((g) => (
                    <button key={g.id} type="button" onClick={() => setShow(g.id)} aria-pressed={show === g.id} data-testid={`todo-show-${g.id}`}
                      className={`rounded px-2.5 py-1 text-xs font-medium ${show === g.id ? "bg-primary text-white" : "text-slate-500 hover:text-slate-900"}`}>
                      {g.label} {g.n}
                    </button>
                  ))}
                </div>
              )}
            </div>
            {visible.length > 0 ? (
              <ul className="divide-y divide-slate-100">
                {visible.map((t) => <TodoRow key={`${t.kind}-${t.program_id}-${t.ref || t.date}`} t={t} onNotNeeded={setNotNeeded} />)}
              </ul>
            ) : (
              <div className="flex flex-col items-center px-5 py-12 text-center" data-testid="todo-empty">
                <CheckCircle2 className="mb-2 h-7 w-7 text-slate-300" />
                <p className="text-sm font-medium text-slate-600">Nothing to do right now</p>
              </div>
            )}
            <p className="border-t border-slate-100 px-5 py-3 text-[11px] text-slate-500" data-testid="todo-start-note">
              {today < start
                ? `Reminders start on ${fmtDate(start, { day: "numeric", month: "long", year: "numeric" })}.`
                : `Covers sessions from ${fmtDate(start)}. Attendance is late 2 days after the session.`}
            </p>
          </Card>

          <Card className="overflow-hidden rounded-md border-slate-200" data-testid="my-programs">
            <h2 className="border-b border-slate-200 px-5 py-4 font-display text-lg font-bold text-slate-900">My programs</h2>
            {programs.length === 0 ? (
              <p className="px-5 py-8 text-center text-sm text-slate-500">
                No programs yet. Create one in <Link className="font-medium text-blue-600 hover:underline" to="/programs">Programs</Link>, or ask an administrator to assign one to you.
              </p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="text-left text-xs text-slate-500">
                      <th className="px-5 py-2.5 font-medium">Program</th>
                      <th className="px-5 py-2.5 text-right font-medium">Sessions held</th>
                      <th className="px-5 py-2.5 font-medium">Next session</th>
                      <th className="px-5 py-2.5 text-right font-medium">To do</th>
                    </tr>
                  </thead>
                  <tbody>
                    {programs.map((p) => (
                      <tr key={p.id} className="border-t border-slate-100" data-testid="my-program-row">
                        <td className="px-5 py-3">
                          <Link className="font-medium text-slate-900 hover:underline" to={`/programs?program=${encodeURIComponent(p.id)}`}>{p.name}</Link>
                          <div className="text-xs text-slate-500">{p.client}{p.covering_for && ` · covering for ${p.covering_for}`}</div>
                        </td>
                        <td className="px-5 py-3 text-right font-mono-data text-slate-700">{p.has_schedule ? `${p.held} of ${p.sessions}` : "–"}</td>
                        <td className="px-5 py-3 text-xs text-slate-600">
                          {p.next ? <>{fmtDate(p.next.date)}<div className="text-slate-500">{p.next.module}</div></> : (p.has_schedule && "None planned") || "No schedule yet"}
                        </td>
                        <td className={`px-5 py-3 text-right font-mono-data ${p.todo ? "font-semibold text-slate-900" : "text-slate-400"}`}>{p.todo}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </div>

        <div><NotesPanel programs={programs} today={today} /></div>
      </div>

      {notNeeded && <NotNeededDialog todo={notNeeded} onClose={() => setNotNeeded(null)} onSave={mark} />}
    </div>
  );
}
