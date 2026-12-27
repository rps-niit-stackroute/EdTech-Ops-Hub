import { Fragment, useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import { MONTHS, fmtDate } from "@/lib/dates";
import { sessionStatus } from "@/lib/sessions";
import { errorText } from "@/lib/errors";
import { toast } from "sonner";
import { downloadBlob, extractErrorMessage } from "@/components/AttendanceShared";
import MonthStepper from "@/components/MonthStepper";
import { OwnerEditor } from "@/components/OwnerFields";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { ChevronDown, ChevronRight, Download, Loader2, UserCog } from "lucide-react";

const SOW_LABELS = {
  none: ["Nothing to bill", "text-slate-400"], not_due: ["Month still running", "text-slate-500"],
  not_done: ["Not downloaded", "text-red-700"], partial: ["Some mentors missing", "text-amber-700"],
  changed: ["Changed since", "text-amber-700"], done: ["Done", "text-emerald-700"],
};

const nameOf = (s) => s.module || "(no module name)";

function Total({ label, value, note, id }) {
  return (
    <Card className="rounded-md border-slate-200 p-4" data-testid={`total-${id}`}>
      <div className="font-mono-data text-2xl font-bold text-slate-900">{value}</div>
      <div className="mt-0.5 text-xs font-medium text-slate-600">{label}</div>
      {note && <div className="mt-0.5 text-[11px] text-slate-500">{note}</div>}
    </Card>
  );
}

function SessionLines({ program, onUndo }) {
  if (!program.sessions.length) return <p className="text-xs text-slate-500">No sessions this month.</p>;
  return (
    <table className="w-full text-xs">
      <tbody>
        {program.sessions.map((s) => {
          const [label, tone] = sessionStatus(s);
          return (
            <tr key={s.ref} className="border-b border-slate-100 last:border-0" data-testid="overview-session">
              <td className="w-28 py-2 font-mono-data text-slate-600">{fmtDate(s.date)}</td>
              <td className="py-2 pr-3 text-slate-800">{nameOf(s)}<div className="text-slate-500">{s.mentors.join(", ")}</div></td>
              <td className="w-32 py-2 text-slate-600">{s.saved ? `${s.saved.present} of ${s.saved.enrolled} present` : ""}</td>
              <td className={`w-56 py-2 ${tone}`}>
                {label}
                {s.bucket === "checking" && <div className="text-slate-500">{s.reasons.join(", ")}</div>}
                {s.decision && (
                  <div className="text-slate-500">
                    {s.decision === "count" ? "Counted" : "Left out"} by {s.decided_by}{" · "}
                    <button type="button" className="font-medium text-blue-600 hover:underline" onClick={() => onUndo(program.id, s.ref)} data-testid="undo-decision">Undo</button>
                  </div>
                )}
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

function ProgramsTable({ data, onUndo, onOwner, onDownload, downloading }) {
  const [open, setOpen] = useState({});
  const active = data.programs.filter((p) => p.sessions.length > 0);
  const idle = data.programs.filter((p) => p.sessions.length === 0);
  const num = "px-3 py-3 text-right font-mono-data";
  return (
    <>
      <Card className="overflow-hidden rounded-md border-slate-200">
        <div className="overflow-x-auto">
          <table className="w-full text-sm" data-testid="overview-table">
            <thead>
              <tr className="border-b border-slate-200 bg-slate-50 text-left text-xs text-slate-500">
                <th className="w-8 px-2 py-2.5"><span className="sr-only">Sessions</span></th>
                <th className="px-3 py-2.5 font-medium">Program</th>
                <th className="px-3 py-2.5 font-medium">Owner</th>
                <th className="px-3 py-2.5 text-right font-medium">Completed</th>
                <th className="px-3 py-2.5 text-right font-medium">Pending</th>
                <th className="px-3 py-2.5 text-right font-medium">Total</th>
                <th className="px-3 py-2.5 text-right font-medium">Needs checking</th>
                <th className="px-3 py-2.5 font-medium">SOW</th>
                <th className="w-10 px-2 py-2.5"><span className="sr-only">Download</span></th>
              </tr>
            </thead>
            <tbody>
              {active.map((p) => {
                const [sow, tone] = SOW_LABELS[p.sow.state];
                return (
                  <Fragment key={p.id}>
                    <tr className="border-b border-slate-100" data-testid="overview-row">
                      <td className="px-2 py-3">
                        <Button size="sm" variant="ghost" className="h-7 w-7 p-0" aria-expanded={!!open[p.id]} aria-label={`Sessions of ${p.name}`}
                          onClick={() => setOpen((o) => ({ ...o, [p.id]: !o[p.id] }))} data-testid="overview-expand">
                          {open[p.id] ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
                        </Button>
                      </td>
                      <td className="px-3 py-3"><div className="font-medium text-slate-900">{p.name}</div><div className="text-xs text-slate-500">{p.client}</div></td>
                      <td className="px-3 py-3">
                        <button type="button" onClick={() => onOwner(p)} className="group text-left text-slate-700 hover:text-slate-900" data-testid="overview-owner">
                          <span className="inline-flex items-center gap-1.5">{p.owner_name || "Nobody"} <UserCog className="h-3.5 w-3.5 text-slate-400" /></span>
                          {p.backup_name && <span className="block text-xs text-slate-500">Covering: {p.backup_name}</span>}
                        </button>
                      </td>
                      <td className={num}>{p.completed}</td>
                      <td className={num}>{p.pending}{p.missing > 0 && <div className="text-xs font-medium text-red-700">{p.missing} missing</div>}</td>
                      <td className={`${num} font-semibold`}>{p.total}</td>
                      <td className={`${num} ${p.checking ? "text-amber-700" : "text-slate-400"}`}>{p.checking}</td>
                      <td className={`px-3 py-3 text-xs ${tone}`}>{sow}{p.sow.by && <div className="text-slate-500">{p.sow.by}, {fmtDate(p.sow.at)}</div>}</td>
                      <td className="px-2 py-3">
                        <Button size="sm" variant="ghost" className="h-7 w-7 p-0" disabled={downloading} onClick={() => onDownload(p.id)}
                          title="Download this program's attendance" aria-label={`Download ${p.name}`} data-testid="overview-download-one"><Download className="h-4 w-4" /></Button>
                      </td>
                    </tr>
                    {open[p.id] && <tr className="border-b border-slate-100 bg-slate-50"><td /><td colSpan={8} className="px-3 py-3"><SessionLines program={p} onUndo={onUndo} /></td></tr>}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
        {active.length === 0 && <p className="px-5 py-12 text-center text-sm text-slate-500" data-testid="overview-empty">No sessions in {data.month_label}.</p>}
      </Card>
      {idle.length > 0 && (
        <Card className="mt-6 rounded-md border-slate-200 p-5" data-testid="overview-idle">
          <h3 className="text-sm font-semibold text-slate-800">Nothing in {data.month_label} ({idle.length})</h3>
          <ul className="mt-2 divide-y divide-slate-100 text-sm">
            {idle.map((p) => (
              <li key={p.id} className="flex items-center justify-between gap-3 py-2">
                <span className="text-slate-700">{p.name}{!p.has_schedule && <span className="ml-2 text-xs text-amber-700">No schedule uploaded</span>}</span>
                <button type="button" onClick={() => onOwner(p)} className="inline-flex items-center gap-1.5 text-xs text-slate-600 hover:text-slate-900">{p.owner_name || "Nobody"} <UserCog className="h-3.5 w-3.5 text-slate-400" /></button>
              </li>
            ))}
          </ul>
        </Card>
      )}
    </>
  );
}

// A list grouped by program where ticked rows share the same two actions.
function TickList({ groups, picked, setPicked, actions, busy, id }) {
  const all = groups.flatMap((g) => g.items.map((i) => i.key));
  const chosen = all.filter((k) => picked[k]);
  const setMany = (keys, on) => setPicked((p) => ({ ...p, ...Object.fromEntries(keys.map((k) => [k, on])) }));
  return (
    <Card className="rounded-md border-slate-200" data-testid={id}>
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-5 py-3">
        <label className="flex items-center gap-2 text-sm text-slate-700">
          <Checkbox checked={chosen.length === all.length} onCheckedChange={(v) => setMany(all, !!v)} data-testid={`${id}-all`} />
          {chosen.length ? `${chosen.length} selected` : "Select all"}
        </label>
        <div className="flex flex-wrap gap-2">
          {actions.map((a, i) => (
            <Button key={a.label} size="sm" variant={i ? "outline" : "default"}  disabled={!chosen.length || busy} onClick={() => a.run(chosen)} data-testid={a.testid}>{a.label}</Button>
          ))}
        </div>
      </div>
      {groups.map((g) => (
        <div key={g.name} className="border-b border-slate-100 px-5 py-3 last:border-0">
          <h3 className="text-sm font-semibold text-slate-900">{g.name}</h3>
          <ul className="mt-1">
            {g.items.map((i) => (
              <li key={i.key}>
                <label className="flex cursor-pointer items-start gap-3 py-1.5 text-sm" data-testid={`${id}-row`}>
                  <Checkbox className="mt-0.5" checked={!!picked[i.key]} onCheckedChange={(v) => setMany([i.key], !!v)} />
                  <span className="w-24 shrink-0 font-mono-data text-xs leading-5 text-slate-600">{fmtDate(i.date)}</span>
                  <span className="min-w-0 flex-1 text-slate-800">{i.name}<span className="block text-xs text-slate-500">{i.note}</span></span>
                </label>
              </li>
            ))}
          </ul>
        </div>
      ))}
    </Card>
  );
}

export default function Overview() {
  // The dashboard links here with a month and a tab ("/all-programs?month=7&year=2026&tab=checking").
  const [linked] = useState(() => new URLSearchParams(window.location.search));
  const [when, setWhen] = useState(() => {
    const d = new Date();
    const [month, year] = [Number(linked.get("month")), Number(linked.get("year"))];
    return month >= 1 && month <= 12 && year >= 2000 && year <= 2100 ? { month, year } : { month: d.getMonth() + 1, year: d.getFullYear() };
  });
  const [data, setData] = useState(null);
  const [review, setReview] = useState([]);
  const [failed, setFailed] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const [picked, setPicked] = useState({});
  const [owner, setOwner] = useState(null);
  const latest = useRef(0); // moving through months quickly mustn't show an earlier answer

  const load = useCallback(() => {
    const mine = ++latest.current;
    setLoading(true);
    return Promise.all([api.get("/overview", { params: when }), api.get("/mentor-review")])
      .then(([o, m]) => { if (mine === latest.current) { setData(o.data); setReview(m.data.sessions); setFailed(false); } })
      .catch((err) => { console.error("Failed to load the overview", err); if (mine === latest.current) setFailed(true); })
      .finally(() => { if (mine === latest.current) setLoading(false); });
  }, [when]);
  useEffect(() => { setPicked({}); load(); }, [load]);

  const move = (n) => setWhen(({ month, year }) => {
    const i = year * 12 + (month - 1) + n;
    return { month: (i % 12) + 1, year: Math.floor(i / 12) };
  });

  const act = async (call, message) => {
    setBusy(true);
    try {
      const r = await call();
      toast.success(message(r.data.updated));
      setPicked({});
    } catch (e) {
      toast.error(errorText(e, "Couldn't save that."));
    } finally {
      await load();
      setBusy(false);
    }
  };
  const plural = (n) => `${n} session${n === 1 ? "" : "s"}`;
  const decide = (keys, decision) => act(
    () => api.post("/session-decisions", { decision, items: keys.map((k) => { const [program_id, ref] = JSON.parse(k); return { program_id, ref }; }) }),
    (n) => ({ count: `${plural(n)} counted.`, skip: `${plural(n)} left out.` }[decision] || "Back under Needs checking."));
  const reviewed = (ids, action) => act(() => api.post("/mentor-review", { session_ids: ids, action }),
    (n) => (action === "clear" ? `Mentor removed from ${plural(n)}.` : `Mentor kept on ${plural(n)}.`));

  const download = async (programId) => {
    setDownloading(true);
    try {
      const r = await api.get("/overview/export", { params: { ...when, ...(programId ? { program_id: programId } : {}) }, responseType: "blob" });
      const url = URL.createObjectURL(r.data);
      downloadBlob(url, decodeURIComponent(r.headers["x-output-filename"] || "Session_Count.xlsx"));
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (e) {
      toast.error(await extractErrorMessage(e, "Couldn't create the Excel file."));
    } finally {
      setDownloading(false);
    }
  };

  const label = `${MONTHS[when.month - 1]} ${when.year}`;
  const checking = (data?.programs || []).map((p) => ({ name: p.name, items: p.sessions.filter((s) => s.bucket === "checking").map((s) => ({
    key: JSON.stringify([p.id, s.ref]), date: s.date, name: nameOf(s),
    note: [s.reasons.join(", "), s.saved && `attendance saved: ${s.saved.present} of ${s.saved.enrolled} present`].filter(Boolean).join(" · "),
  })) })).filter((g) => g.items.length);
  const mentors = Object.values(review.reduce((acc, s) => {
    (acc[s.program_id] ||= { name: s.program_name, items: [] }).items.push({ key: s.id, date: s.date, name: s.module, note: `${s.mentor}, ${s.hours} hours` });
    return acc;
  }, {}));
  const t = data?.totals;

  return (
    <div data-testid="overview-page">
      <header className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="font-display text-4xl font-bold tracking-tight text-slate-900">All Programs</h1>
          <p className="mt-1 text-sm text-slate-500">Every program for one month. Only administrators see this page.</p>
        </div>
        <div className="flex items-center gap-2">
          <MonthStepper label={label} onMove={move} />
          <Button className="ml-2" onClick={() => download()} disabled={downloading || loading} data-testid="overview-download">
            {downloading ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : <Download className="mr-2 h-4 w-4" />} Download Excel
          </Button>
        </div>
      </header>

      {failed && (
        <Card className="mb-6 flex items-center justify-between rounded-md border-red-200 bg-red-50 p-4 text-sm text-red-700" data-testid="overview-error">
          Couldn&apos;t load {label}. <Button size="sm" variant="outline" onClick={load}>Try again</Button>
        </Card>
      )}
      {!data && !failed && <div className="flex h-48 items-center justify-center"><Loader2 className="h-6 w-6 animate-spin text-slate-400" /></div>}

      {data && !failed && (
        <div className={loading ? "opacity-60" : ""}>
          <div className="mb-6 grid grid-cols-2 gap-3 lg:grid-cols-5">
            <Total id="completed" label="Completed" value={t.completed} note="Held, with attendance saved" />
            <Total id="pending" label="Pending" value={t.pending} note={`${t.missing} missing attendance, ${t.upcoming} still to come`} />
            <Total id="sessions" label="Total sessions" value={t.total} note="Completed and pending" />
            <Total id="checking" label="Needs checking" value={t.checking} note="Not in the total yet" />
            <Total id="sow" label="SOWs to do" value={t.sow} />
          </div>

          <Tabs defaultValue={linked.get("tab") === "checking" ? "checking" : "programs"}>
            <TabsList className="mb-4">
              <TabsTrigger value="programs" data-testid="overview-tab-programs">Programs</TabsTrigger>
              <TabsTrigger value="checking" data-testid="overview-tab-checking">Needs checking ({t.checking})</TabsTrigger>
              {review.length > 0 && <TabsTrigger value="mentors" data-testid="overview-tab-mentors">Mentor review ({review.length})</TabsTrigger>}
            </TabsList>

            <TabsContent value="programs">
              <ProgramsTable data={data} onUndo={(pid, ref) => decide([JSON.stringify([pid, ref])], null)} onOwner={setOwner} onDownload={download} downloading={downloading} />
            </TabsContent>

            <TabsContent value="checking">
              <p className="mb-3 text-sm text-slate-600">
                Kick-offs, reserve slots, introspects and activity sessions, and anything without a mentor or module name. None of these is in the total until you count it.
              </p>
              {data.checking_elsewhere.length > 0 && (
                <div className="mb-4 flex flex-wrap items-center gap-2 text-xs text-slate-600" data-testid="checking-elsewhere">
                  Also waiting:
                  {data.checking_elsewhere.map((m) => (
                    <button key={m.month_label} type="button" onClick={() => setWhen({ month: m.month, year: m.year })}
                      className="rounded-md border border-slate-200 bg-white px-2 py-1 font-medium text-slate-700 hover:border-slate-400">{m.month_label} ({m.count})</button>
                  ))}
                </div>
              )}
              {checking.length ? (
                <TickList id="checking" groups={checking} picked={picked} setPicked={setPicked} busy={busy} actions={[
                  { label: "Count", run: (k) => decide(k, "count"), testid: "decide-count" },
                  { label: "Don't count", run: (k) => decide(k, "skip"), testid: "decide-skip" }]} />
              ) : (
                <Card className="rounded-md border-dashed py-12 text-center text-sm text-slate-500" data-testid="checking-empty">Nothing to check in {data.month_label}.</Card>
              )}
            </TabsContent>

            {review.length > 0 && (
              <TabsContent value="mentors">
                <p className="mb-3 text-sm text-slate-600">
                  Older uploads filled in the program&apos;s first mentor wherever the schedule had none, so reserve slots and kick-offs
                  could reach that mentor&apos;s SOW. These are the likely ones, in every month. If other sessions look wrong too, upload that schedule again.
                </p>
                <TickList id="mentor-review" groups={mentors} picked={picked} setPicked={setPicked} busy={busy} actions={[
                  { label: "Remove mentor", run: (k) => reviewed(k, "clear"), testid: "review-clear" },
                  { label: "Mentor is right", run: (k) => reviewed(k, "keep"), testid: "review-keep" }]} />
              </TabsContent>
            )}
          </Tabs>
        </div>
      )}

      {owner && (
        <Dialog open onOpenChange={(o) => !o && setOwner(null)}>
          <DialogContent>
            <DialogHeader>
              <DialogTitle>Who runs {owner.name}?</DialogTitle>
              <DialogDescription>Only the owner, the person covering and administrators can open a program.</DialogDescription>
            </DialogHeader>
            <OwnerEditor program={owner} onSaved={() => { setOwner(null); load(); }} />
          </DialogContent>
        </Dialog>
      )}
    </div>
  );
}
