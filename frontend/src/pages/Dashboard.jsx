import { useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "@/lib/api";
import {
  byMentor, chartMonths, hasAttendance, inFilter, isCounted, monthLabel, monthOf, nearestMonth, presentPct, shiftMonth, tally, trend,
} from "@/lib/dashboard";
import { fmtDate } from "@/lib/dates";
import { programLabel } from "@/lib/programs";
import { useAuth } from "@/context/AuthContext";
import MonthStepper from "@/components/MonthStepper";
import EmptyState from "@/components/design/EmptyState";
import PageHeader from "@/components/design/PageHeader";
import PageSkeleton from "@/components/design/Skeletons";
import StatTile from "@/components/design/StatTile";
import DetailSheet from "@/components/dashboard/DetailSheet";
import MonthsChart from "@/components/dashboard/MonthsChart";
import ProgramsTable from "@/components/dashboard/ProgramsTable";
import ScheduleChanges from "@/components/dashboard/ScheduleChanges";
import { ComingUp, Mentors } from "@/components/dashboard/SidePanels";
import { Button } from "@/components/ui/button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { AlertTriangle, CalendarDays, ClipboardX, SearchCheck, UserCheck, X } from "lucide-react";

const ALL = "all";
const NEXT_SESSIONS = 5;

function Filter({ label, value, onChange, all, options, testid, className }) {
  return (
    <Select value={value || ALL} onValueChange={(v) => onChange(v === ALL ? "" : v)}>
      <SelectTrigger className={`h-9 bg-card ${className}`} aria-label={label} data-testid={testid}><SelectValue /></SelectTrigger>
      <SelectContent>
        <SelectItem value={ALL}>{all}</SelectItem>
        {options.map((o) => <SelectItem key={o.value} value={o.value}>{o.label}</SelectItem>)}
      </SelectContent>
    </Select>
  );
}

export default function Dashboard() {
  const role = useAuth()?.user?.role;
  const [data, setData] = useState(null);
  const [failed, setFailed] = useState(false);
  const [changes, setChanges] = useState([]);
  const [view, setView] = useState(null);
  // Kept in the address, so going back from a program or a session returns to the same view.
  const [params, setParams] = useSearchParams();

  const load = useCallback(() => {
    setFailed(false);
    api.get("/dashboard").then((r) => setData(r.data))
      .catch((err) => { console.error("Failed to load the dashboard", err); setFailed(true); });
    api.get("/schedule-changes/recent").then((r) => setChanges(r.data?.changes || []))
      .catch((err) => console.error("Failed to load the schedule changes", err));
  }, []);
  useEffect(() => { load(); }, [load]);

  const programs = useMemo(() => Object.fromEntries((data?.programs || []).map((p) => [p.id, p])), [data]);

  if (failed) {
    return <EmptyState icon={AlertTriangle} title="Couldn't load the dashboard" testid="dashboard-error" action={<Button variant="outline" onClick={load}>Try again</Button>} />;
  }
  if (!data) return <PageSkeleton tiles={5} charts={2} label="Loading the dashboard" />;

  const today = monthOf(data.today);
  const month = /^\d{4}-(0[1-9]|1[0-2])$/.test(params.get("month") || "") ? params.get("month") : today;
  const filter = { client: params.get("client") || "", program: programs[params.get("program")] ? params.get("program") : "" };
  const set = (patch) => setParams((p) => {
    const next = new URLSearchParams(p);
    for (const [k, v] of Object.entries(patch)) { if (v) next.set(k, v); else next.delete(k); }
    return next;
  }, { replace: true });

  const label = monthLabel(month);
  const clients = [...new Set(data.programs.map((p) => p.client).filter(Boolean))].sort((a, b) => a.localeCompare(b));
  const chosen = data.programs.filter((p) => inFilter(p, filter));
  const ids = new Set(chosen.map((p) => p.id));
  const sessions = data.sessions.filter((s) => ids.has(s.program_id));
  const inMonth = sessions.filter((s) => monthOf(s.date) === month);
  const clashes = data.clashes.filter((c) => monthOf(c.date) === month && c.program_ids.some((id) => ids.has(id)));
  const t = tally(inMonth);
  // Attendance taken before reminders began often wasn't linked to a program, so it isn't raised as a problem.
  const owed = inMonth.some((s) => s.bucket === "pending" && s.state === "missing" && s.date >= data.reminders_start);
  const comingUp = sessions.filter((s) => s.date >= data.today && s.bucket === "pending").slice(0, NEXT_SESSIONS);
  const elsewhere = inMonth.length === 0 && nearestMonth(sessions, month);
  const filtered = filter.client || filter.program;

  const openMonth = (kind) => setView({ title: `Sessions in ${label}`, note: filtered ? "For the client or program you've chosen" : "Every program", sessions: kind ? inMonth : inMonth.filter(isCounted), kind });
  const openProgram = (p) => setView({
    title: programLabel(p), program: p, note: [p.owner_name && `Owner: ${p.owner_name}`, "sessions from the last 12 months on"].filter(Boolean).join(" · "),
    sessions: data.sessions.filter((s) => s.program_id === p.id),
  });

  return (
    <div className="space-y-5" data-testid="dashboard-page">
      <PageHeader title="Dashboard" subtitle={role === "team_member" ? "Your programs, one month at a time." : "Every program, one month at a time."}
        actions={(
          <>
            {clients.length > 1 && (
              <Filter label="Client" value={filter.client} all="All clients" testid="filter-client" className="w-40"
                options={clients.map((c) => ({ value: c, label: c }))}
                onChange={(client) => set({ client, program: client && programs[filter.program]?.client !== client ? "" : filter.program })} />
            )}
            {data.programs.length > 1 && (
              <Filter label="Program" value={filter.program} all="All programs" testid="filter-program" className="w-56"
                options={data.programs.filter((p) => inFilter(p, { client: filter.client })).map((p) => ({ value: p.id, label: programLabel(p) }))}
                onChange={(program) => set({ program })} />
            )}
            {filtered && <Button variant="ghost" size="sm" className="h-9 px-2" onClick={() => set({ client: "", program: "" })} data-testid="filter-clear"><X className="mr-1 h-4 w-4" /> Clear</Button>}
            <MonthStepper label={label} atStart={month <= monthOf(data.first_date)} onMove={(n) => set({ month: shiftMonth(month, n) })} />
            {month !== today && <Button variant="outline" size="sm" className="h-9" onClick={() => set({ month: "" })} data-testid="month-today">This month</Button>}
          </>
        )} />

      <ScheduleChanges changes={changes.filter((c) => !filtered || ids.has(c.program_id))} canOpen={role !== "viewer"} />

      {elsewhere && (
        <div className="flex flex-wrap items-center gap-3 rounded-md border bg-accent px-4 py-2.5 text-sm text-accent-foreground" data-testid="month-empty">
          <CalendarDays className="h-4 w-4 shrink-0" /> No sessions in {label}.
          <Button size="sm" className="h-7 text-xs" onClick={() => set({ month: elsewhere })} data-testid="month-elsewhere">Go to {monthLabel(elsewhere)}</Button>
        </div>
      )}

      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5" data-testid="dashboard-tiles">
        <StatTile testid="tile-sessions" icon={CalendarDays} label="Sessions" value={t.total} disabled={!t.total}
          hint={t.total ? `${t.completed} completed, ${t.upcoming} still to come · ${t.hours} hours` : "Nothing scheduled"} onClick={() => openMonth()} />
        <StatTile testid="tile-missing" icon={ClipboardX} label="Attendance missing" value={t.missing} disabled={!t.missing}
          tone={owed ? "text-red-700" : undefined} accent={owed ? "border-t-red-500" : ""}
          hint={(owed && "Held, but nothing is saved") || (t.missing ? `From before reminders start on ${fmtDate(data.reminders_start)}` : "Nothing is owed")} onClick={() => openMonth("missing")} />
        <StatTile testid="tile-checking" icon={SearchCheck} label="Needs checking" value={t.checking} disabled={!t.checking}
          tone={t.checking ? "text-amber-700" : undefined} accent={t.checking ? "border-t-amber-500" : ""}
          hint={t.checking ? "An administrator decides if they count" : "Nothing to decide"} onClick={() => openMonth("checking")} />
        <StatTile testid="tile-attendance" icon={UserCheck} label="Average attendance" value={t.attendance === null ? "–" : `${t.attendance}%`} disabled={!t.saved}
          hint={t.saved ? `From ${t.saved} session${t.saved === 1 ? "" : "s"} with attendance` : "No attendance saved"}
          onClick={() => setView({ title: `Attendance in ${label}`, note: "Lowest first", sessions: inMonth.filter(hasAttendance).sort((a, b) => presentPct(a) - presentPct(b)) })} />
        <StatTile testid="tile-clashes" icon={AlertTriangle} label="Mentor clashes" value={clashes.length} disabled={!clashes.length}
          tone={clashes.length ? "text-red-700" : undefined} accent={clashes.length ? "border-t-red-500" : ""}
          hint={clashes.length ? "Two sessions at the same time" : "Nobody is double-booked"}
          onClick={() => setView({ title: `Mentor clashes in ${label}`, note: "The same mentor is on two sessions at once", clashes })} />
      </div>

      <div className="grid grid-cols-1 gap-5 xl:grid-cols-3">
        <div className="xl:col-span-2"><MonthsChart rows={trend(sessions, chartMonths(month, today))} month={month} onMonth={(m) => set({ month: m === today ? "" : m })} /></div>
        <ComingUp sessions={comingUp} programs={programs} onOpen={openProgram} />
        <div className="xl:col-span-2"><ProgramsTable programs={chosen.filter((p) => p.status !== "completed" || filter.program)} onOpen={openProgram} /></div>
        <Mentors mentors={byMentor(inMonth)} month={label}
          onOpen={(m) => setView({ title: m.name, note: `Sessions in ${label}`, sessions: inMonth.filter((s) => s.mentors.includes(m.name)) })} />
      </div>

      {view && <DetailSheet view={view} programs={programs} role={role} onClose={() => setView(null)} />}
    </div>
  );
}
