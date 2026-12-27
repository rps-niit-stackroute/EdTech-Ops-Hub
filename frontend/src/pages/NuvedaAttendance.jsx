import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { toast } from "sonner";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Checkbox } from "@/components/ui/checkbox";
import {
  FileSpreadsheet, Loader2, Download, CheckCircle2, XCircle, RotateCcw, GraduationCap, MessageSquareText,
} from "lucide-react";
import {
  FileDrop, extractErrorMessage, downloadBlob, Stat, FeedbackSummary,
} from "@/components/AttendanceShared";
import ProgramPicker, { useProgramPick } from "@/components/ProgramPicker";
import SessionChoice, { SavedNotes, useAttendanceSessions } from "@/components/SessionChoice";
import ThresholdControl, { useThreshold } from "@/components/ThresholdControl";
import { fmtDate } from "@/lib/dates";
import { EMPTY_ROW, resolveRows } from "@/lib/sessionPick";

// Nuveda LMS attendance -> the same consolidated tracker the Teams flows produce.
// One Nuveda report holds every session of the delivery so far, so the file is
// previewed first: sessions the tracker already has are left unticked.

function SessionPicker({ sessions, picked, setPicked, resolved, list }) {
  const change = (key, patch) => setPicked((p) => ({ ...p, [key]: { ...p[key], ...patch } }));
  const newCount = sessions.filter((s) => !s.already_in_tracker).length;
  return (
    <div data-testid="nuveda-session-list">
      <div className="flex items-baseline justify-between">
        <Label className="label-caps">Sessions in this report</Label>
        <span className="text-[11px] text-slate-400">
          {sessions.length} found · {newCount} new
        </span>
      </div>
      <div className="mt-2 max-h-[22rem] space-y-1.5 overflow-y-auto pr-1">
        {sessions.map((s) => {
          const row = picked[s.key] || {};
          return (
            <div
              key={s.key}
              className={`flex flex-wrap items-center gap-2 rounded-md border p-2.5 ${
                row.on ? "border-blue-200 bg-blue-50/40" : "border-slate-200 bg-slate-50"
              }`}
              data-testid="nuveda-session-row"
            >
              <Checkbox
                checked={!!row.on}
                onCheckedChange={(v) => change(s.key, { on: !!v })}
                aria-label={`Add ${s.title}`}
                data-testid="nuveda-session-check"
              />
              <div className="w-28 shrink-0 font-mono-data text-xs text-slate-600">
                {fmtDate(s.date)}
                <div className="text-[10px] text-slate-400">{s.start}–{s.end}</div>
              </div>
              <div className="min-w-[10rem] flex-1 truncate text-xs text-slate-700" title={s.title}>{s.title}</div>
              <span className="w-20 shrink-0 text-right text-[11px] text-slate-500">{s.logged_in} logged in</span>
              {s.already_in_tracker && (
                <span
                  className="shrink-0 rounded bg-slate-200 px-1.5 py-0.5 text-[10px] font-medium text-slate-600"
                  data-testid="nuveda-session-existing"
                >
                  In tracker
                </span>
              )}
              {row.on && (
                <div className="w-full pl-6">
                  <SessionChoice
                    id="nuveda"
                    row={row}
                    resolved={resolved[s.key]}
                    list={list}
                    onChange={(patch) => change(s.key, patch.ref === "extra" ? { ...patch, name: s.title } : patch)}
                  />
                </div>
              )}
            </div>
          );
        })}
      </div>
      <p className="mt-1 text-[11px] text-slate-400">
        Each one is matched to the program&apos;s schedule by date. Sessions already in the tracker are unticked;
        tick one to replace it.
      </p>
    </div>
  );
}

function NameList({ title, names, tone, testid }) {
  if (!names?.length) return null;
  const color = { amber: "text-amber-700", blue: "text-blue-700", red: "text-red-700", slate: "text-slate-500" }[tone];
  return (
    <p className={`mt-2 text-xs ${color}`} data-testid={testid}>
      <span className="font-medium">{title}:</span> {names.join(", ")}
    </p>
  );
}

function DaySummary({ d }) {
  return (
    <div className="rounded-md border border-slate-200 p-3" data-testid="nuveda-day-summary">
      <div className="text-sm font-medium leading-snug text-slate-800">{d.session_name}</div>
      <div className="font-mono-data text-xs text-slate-400">{fmtDate(d.session_date)} · {d.window}</div>
      <div className="mt-2 grid grid-cols-3 gap-2 text-center">
        <Stat label="Enrolled" value={d.enrolled} />
        <Stat label="Present" value={d.present} className="text-green-600" />
        <Stat label="Absent" value={d.absent} className="text-red-600" />
      </div>
      <SavedNotes d={d} />
      <NameList
        tone="red"
        testid="nuveda-day-yes-short"
        title="Nuveda says present, but below the threshold"
        names={d.nuveda_yes_below_threshold}
      />
      <NameList
        tone="amber"
        testid="nuveda-day-no-login"
        title="Marked present in Nuveda with no login time (counted absent; please confirm)"
        names={d.nuveda_marked_no_login}
      />
      <NameList
        tone="blue"
        testid="nuveda-day-away"
        title="Away 15+ min mid-session"
        names={d.left_mid_session?.map((x) => `${x.name} (${x.away_minutes} min)`)}
      />
      <NameList tone="amber" testid="nuveda-day-unmatched" title="Not on the tracker" names={d.unmatched} />
      <NameList
        tone="blue"
        testid="nuveda-day-needs-review"
        title="Marked absent, but share a first name with someone who logged in"
        names={d.needs_review?.map((r) => `${r.name} (${r.candidate}?)`)}
      />
    </div>
  );
}

export default function NuvedaAttendance() {
  const [tracker, setTracker] = useState(null);
  const [report, setReport] = useState(null);
  const pick = useProgramPick();
  const { programId, setProgramId } = pick;
  const [feedback, setFeedback] = useState(null);
  const cutoff = useThreshold(pick);
  const list = useAttendanceSessions(pick);
  const [preview, setPreview] = useState(null);
  const [picked, setPicked] = useState({}); // key -> {on} + EMPTY_ROW
  const [previewing, setPreviewing] = useState(false);
  const [previewError, setPreviewError] = useState("");
  const [status, setStatus] = useState("idle"); // idle | loading | success | error
  const [result, setResult] = useState(null);
  const [errorMsg, setErrorMsg] = useState("");
  const [blobUrl, setBlobUrl] = useState(null);

  // Re-read the report whenever it, the tracker or the program changes: each one
  // changes which sessions are new or what they'd be called.
  useEffect(() => {
    if (!report) {
      setPreview(null);
      setPicked({});
      return undefined;
    }
    let cancelled = false;
    const fd = new FormData();
    fd.append("report", report);
    if (tracker) fd.append("tracker", tracker);
    if (programId) fd.append("program_id", programId);
    setPreviewing(true);
    setPreviewError("");
    api.post("/attendance/nuveda/preview", fd)
      .then((r) => {
        if (cancelled) return;
        setPreview(r.data);
        setPicked(Object.fromEntries(r.data.sessions.map((s) => [
          s.key, { ...EMPTY_ROW, on: !s.already_in_tracker, fileDate: s.date },
        ])));
      })
      .catch((e) => {
        if (cancelled) return;
        setPreview(null);
        setPicked({});
        setPreviewError(e.response?.data?.detail || "Couldn't read this Nuveda report.");
      })
      .finally(() => { if (!cancelled) setPreviewing(false); });
    return () => { cancelled = true; };
  }, [report, tracker, programId]);

  const chosen = (preview?.sessions || []).filter((s) => picked[s.key]?.on);
  const matched = resolveRows(chosen.map((s) => picked[s.key]), list.sessions);
  const resolved = Object.fromEntries(chosen.map((s, i) => [s.key, matched[i]]));
  const matchedOk = matched.every((m) => m.ready);
  const ready = pick.ready && tracker && report && preview && (chosen.length > 0 || feedback) && matchedOk;

  const reset = () => {
    setStatus("idle");
    setResult(null);
    setErrorMsg("");
    setTracker(null);
    setReport(null);
    setFeedback(null);
    setProgramId("");
    cutoff.reset();
    if (blobUrl) URL.revokeObjectURL(blobUrl);
    setBlobUrl(null);
  };

  const submit = async () => {
    if (!ready) {
      if (!pick.ready) toast.error("Select a program with a schedule first.");
      else if (!matchedOk) toast.error("Match every ticked session to the schedule.");
      else toast.error("Add the tracker and the Nuveda report, and tick at least one session.");
      return;
    }
    setStatus("loading");
    setErrorMsg("");
    const fd = new FormData();
    fd.append("tracker", tracker);
    fd.append("report", report);
    chosen.forEach((s) => {
      fd.append("session_keys", s.key);
      fd.append("session_names", resolved[s.key].name);
      fd.append("session_dates", resolved[s.key].date);
      fd.append("schedule_refs", resolved[s.key].ref);
      fd.append("replaces", resolved[s.key].replace ? "1" : "");
    });
    fd.append("threshold", String(cutoff.threshold));
    fd.append("program_id", programId);
    if (feedback) fd.append("feedback", feedback);
    try {
      const res = await api.post("/attendance/nuveda", fd, { responseType: "blob" });
      const info = JSON.parse(decodeURIComponent(res.headers["x-process-info"] || "%7B%7D"));
      const fname = decodeURIComponent(res.headers["x-output-filename"] || "updated_tracker.xlsx");
      setBlobUrl(URL.createObjectURL(res.data));
      setResult({ ...info, fname });
      setStatus("success");
      setPicked((p) => ({ ...p, ...Object.fromEntries(chosen.map((s) => [s.key, { ...p[s.key], done: true, replace: false }])) }));
      list.reload();
      toast.success(`${info.sessions_processed} Nuveda session(s) added to the tracker.`);
    } catch (e) {
      const msg = await extractErrorMessage(e, "Processing failed.");
      setErrorMsg(msg);
      setStatus("error");
      list.reload();
      toast.error(msg);
    }
  };

  return (
    <div className="grid grid-cols-1 gap-6 lg:grid-cols-5" data-testid="nuveda-attendance">
      <Card className="rounded-md border-slate-200 p-6 lg:col-span-3">
        <div className="space-y-5">
          <ProgramPicker
            pick={pick}
            testid="nuveda-program-select"
            hint="Matches each session to the program's schedule and saves the attendance to the program's records."
          />

          <FileDrop
            id="nuveda-tracker-file"
            label="Existing Consolidated Tracker (.xlsx)"
            accept=".xlsx"
            file={tracker}
            onChange={setTracker}
            testid="nuveda-tracker-input"
          />
          <FileDrop
            id="nuveda-report-file"
            label="Nuveda Attendance Report (.xlsx)"
            accept=".xlsx"
            file={report}
            onChange={setReport}
            testid="nuveda-report-input"
          />

          {previewing && (
            <p className="flex items-center gap-2 text-xs text-slate-500" data-testid="nuveda-previewing">
              <Loader2 className="h-3.5 w-3.5 animate-spin text-blue-500" /> Reading the report…
            </p>
          )}
          {previewError && !previewing && (
            <p className="text-xs text-red-600" data-testid="nuveda-preview-error">{previewError}</p>
          )}
          {preview && !previewing && (
            <SessionPicker sessions={preview.sessions} picked={picked} setPicked={setPicked} resolved={resolved} list={list} />
          )}

          <div className="rounded-md border border-slate-200 p-4">
            <div className="flex items-center gap-2">
              <MessageSquareText className="h-4 w-4 text-slate-500" />
              <Label className="label-caps">Feedback Export (optional)</Label>
            </div>
            <p className="mt-1 text-[11px] text-slate-400">
              Nuveda&apos;s report has no feedback. Add the feedback-form export to fill the tracker&apos;s Feedback
              sheet, exactly as in the Teams flow.
            </p>
            <div className="mt-3">
              <FileDrop
                id="nuveda-feedback-file"
                label="Feedback Export (.xlsx)"
                accept=".xlsx"
                file={feedback}
                onChange={setFeedback}
                testid="nuveda-feedback-input"
              />
            </div>
          </div>

          <ThresholdControl pick={pick} control={cutoff} id="nuveda">
            Present = logged-in time inside the session&apos;s start and end, with every re-join added up, at
            least this share of the session. Nuveda&apos;s own Yes/No isn&apos;t used.
          </ThresholdControl>

          <Button
            className="w-full"
            onClick={submit}
            disabled={status === "loading" || !ready}
            data-testid="nuveda-process-btn"
          >
            {status === "loading" ? (
              <><Loader2 className="mr-2 h-4 w-4 animate-spin" /> Adding {chosen.length} session(s)…</>
            ) : (
              <><FileSpreadsheet className="mr-2 h-4 w-4" /> Add to Tracker &amp; Download</>
            )}
          </Button>
        </div>
      </Card>

      <div className="lg:col-span-2">
        {status === "idle" && (
          <Card className="flex h-full min-h-[260px] flex-col items-center justify-center rounded-md border-dashed border-slate-300 p-6 text-center">
            <GraduationCap className="mb-3 h-8 w-8 text-slate-300" />
            <p className="text-sm text-slate-400">
              Add your consolidated tracker and the Nuveda attendance report. The new sessions are added to the
              Consolidated, Overall Attendance and Login sheets in the tracker&apos;s own format, with attentiveness
              worked out from login time.
            </p>
          </Card>
        )}

        {status === "loading" && (
          <Card className="flex h-full min-h-[260px] flex-col items-center justify-center rounded-md border-slate-200 p-6 text-center">
            <Loader2 className="mb-3 h-8 w-8 animate-spin text-blue-500" />
            <p className="text-sm text-slate-500">Working out login time and adding each session…</p>
          </Card>
        )}

        {status === "success" && result && (
          <Card className="rounded-md border-green-200 bg-white p-6" data-testid="nuveda-success">
            <div className="flex items-center gap-2 text-green-600">
              <CheckCircle2 className="h-5 w-5" />
              <span className="font-semibold">{result.sessions_processed} session(s) added</span>
            </div>
            {result.skipped?.length > 0 && (
              <p className="mt-1 text-xs text-slate-500" data-testid="nuveda-skipped">
                Left out: {result.skipped.map((s) => fmtDate(s.date)).join(", ")}
              </p>
            )}

            <Button
              className="mt-5 w-full bg-green-600 hover:bg-green-700"
              onClick={() => downloadBlob(blobUrl, result.fname)}
              data-testid="nuveda-download-btn"
            >
              <Download className="mr-2 h-4 w-4" /> Download {result.fname}
            </Button>

            <div className="mt-4 space-y-3">
              {result.days?.map((d) => <DaySummary key={`${d.session_date}-${d.window}`} d={d} />)}
            </div>

            {result.feedback && (
              <div className="mt-4 rounded-md border border-slate-200 p-3" data-testid="nuveda-feedback-summary">
                <div className="flex items-center gap-1.5 text-sm font-medium text-slate-800">
                  <MessageSquareText className="h-4 w-4 text-slate-500" />
                  Feedback consolidation
                </div>
                <FeedbackSummary feedback={result.feedback} />
              </div>
            )}

            <Button variant="ghost" className="mt-3 w-full" onClick={reset} data-testid="nuveda-reset-btn">
              <RotateCcw className="mr-2 h-4 w-4" /> Process another report
            </Button>
          </Card>
        )}

        {status === "error" && (
          <Card className="rounded-md border-red-200 bg-red-50/50 p-6" data-testid="nuveda-error">
            <div className="flex items-center gap-2 text-red-600">
              <XCircle className="h-5 w-5" />
              <span className="font-semibold">Processing failed</span>
            </div>
            <p className="mt-2 text-sm text-red-600">{errorMsg}</p>
            <p className="mt-2 text-xs text-slate-500">Nothing was saved. Your files and choices are still there.</p>
            <Button variant="outline" className="mt-4 w-full" onClick={() => setStatus("idle")}>
              <RotateCcw className="mr-2 h-4 w-4" /> Try again
            </Button>
          </Card>
        )}
      </div>
    </div>
  );
}
