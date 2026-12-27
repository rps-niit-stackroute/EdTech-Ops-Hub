import { useState } from "react";
import { api } from "@/lib/api";
import { toast } from "sonner";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Tabs, TabsList, TabsTrigger, TabsContent } from "@/components/ui/tabs";
import {
  FileSpreadsheet,
  Loader2,
  Download,
  CheckCircle2,
  AlertTriangle,
  XCircle,
  RotateCcw,
  Layers,
  Trash2,
  MessageSquareText,
} from "lucide-react";
import {
  FileDrop, extractErrorMessage, downloadBlob, Stat, FeedbackSummary,
} from "@/components/AttendanceShared";
import ProgramPicker, { useProgramPick } from "@/components/ProgramPicker";
import SessionChoice, { SavedNotes, useAttendanceSessions } from "@/components/SessionChoice";
import ThresholdControl, { useThreshold } from "@/components/ThresholdControl";
import { fmtDate } from "@/lib/dates";
import { EMPTY_ROW, resolveRows } from "@/lib/sessionPick";
import NuvedaAttendance from "@/pages/NuvedaAttendance";

// "/attendance?program=...&session=..." from My Workspace opens on that session.
const linkedSession = () => new URLSearchParams(window.location.search).get("session");

function SingleSessionTab() {
  const [tracker, setTracker] = useState(null);
  const [teams, setTeams] = useState(null);
  const [row, setRow] = useState(() => ({ ...EMPTY_ROW, ref: linkedSession() }));
  const pick = useProgramPick();
  const { programId, setProgramId } = pick;
  const cutoff = useThreshold(pick);
  const list = useAttendanceSessions(pick);
  const [session] = resolveRows([row], list.sessions);
  const change = (patch) => setRow((r) => ({ ...r, ...patch }));
  const [status, setStatus] = useState("idle"); // idle | loading | success | error
  const [result, setResult] = useState(null);
  const [errorMsg, setErrorMsg] = useState("");
  const [blobUrl, setBlobUrl] = useState(null);
  const [detecting, setDetecting] = useState(false);

  const handleTeamsChange = async (f) => {
    setTeams(f);
    change({ fileDate: "", date: "", dateChoice: null, replace: false, done: false });
    if (!f) return;
    setDetecting(true);
    try {
      const fd = new FormData();
      fd.append("teams", f);
      const r = await api.post("/attendance/detect-date", fd);
      if (r.data?.session_date) {
        change({ fileDate: r.data.session_date });
      } else {
        toast.info("Couldn't find a date in the file. Please choose the session yourself.");
      }
    } catch (err) {
      console.debug("Session date auto-detect failed", err);
    } finally {
      setDetecting(false);
    }
  };

  const reset = () => {
    setStatus("idle");
    setResult(null);
    setErrorMsg("");
    setTracker(null);
    setTeams(null);
    setRow(EMPTY_ROW);
    cutoff.reset();
    setProgramId("");
    if (blobUrl) URL.revokeObjectURL(blobUrl);
    setBlobUrl(null);
  };

  const ready = pick.ready && tracker && teams && !detecting && session.ready;

  const submit = async () => {
    if (!ready) {
      toast.error("Select a program with a schedule, upload both files and choose the session.");
      return;
    }
    setStatus("loading");
    setErrorMsg("");
    const fd = new FormData();
    fd.append("tracker", tracker);
    fd.append("teams", teams);
    fd.append("session_name", session.name);
    fd.append("session_date", session.date);
    fd.append("schedule_ref", session.ref);
    fd.append("replace", session.replace ? "1" : "");
    fd.append("threshold", String(cutoff.threshold));
    fd.append("program_id", programId);
    try {
      const res = await api.post("/attendance/update", fd, { responseType: "blob" });
      const info = JSON.parse(decodeURIComponent(res.headers["x-process-info"] || "%7B%7D"));
      const fname = decodeURIComponent(res.headers["x-output-filename"] || "updated_tracker.xlsx");
      const url = URL.createObjectURL(res.data);
      setBlobUrl(url);
      setResult({ ...info, fname, session_name: session.name, session_date: session.date });
      setStatus("success");
      change({ done: true, replace: false });
      list.reload();
      toast.success("Tracker updated successfully.");
    } catch (e) {
      const msg = await extractErrorMessage(e, "Processing failed.");
      setErrorMsg(msg);
      setStatus("error");
      list.reload();
      toast.error(msg);
    }
  };

  const downloadFile = () => downloadBlob(blobUrl, result?.fname);

  return (
    <div className="grid grid-cols-1 gap-6 lg:grid-cols-5">
      <Card className="rounded-md border-slate-200 p-6 lg:col-span-3">
        <div className="space-y-5">
          <ProgramPicker
            pick={pick}
            testid="attendance-program-select"
            hint="Saves this session to the program's records. Its scheduled length also caps the attendance calculation, so a meeting left running late doesn't skew the numbers."
          />
          <FileDrop id="tracker-file" label="Existing Tracker Excel (.xlsx)" accept=".xlsx" file={tracker} onChange={setTracker} testid="attendance-tracker-input" />
          <FileDrop id="teams-file" label="Teams Attendance Export (.csv / .xlsx)" accept=".csv,.xlsx" file={teams} onChange={handleTeamsChange} testid="attendance-teams-input" />

          <div>
            <Label className="label-caps flex items-center gap-1.5">
              Session
              {detecting && <Loader2 className="h-3 w-3 animate-spin text-blue-500" />}
            </Label>
            <div className="mt-2">
              <SessionChoice id="attendance" row={row} resolved={session} list={list} onChange={change} />
            </div>
            <p className="mt-1 text-[11px] text-slate-400" data-testid="attendance-file-date">
              {row.fileDate
                ? `The Teams file is from ${fmtDate(row.fileDate)}.`
                : "Comes from the program's schedule, and is chosen for you when the Teams file's date matches one."}
            </p>
          </div>

          <ThresholdControl pick={pick} control={cutoff} id="attendance">
            A participant is marked <b>Present</b> if their in-meeting minutes ÷ session minutes ≥ threshold.
          </ThresholdControl>

          <Button
            className="w-full"
            onClick={submit}
            disabled={status === "loading" || !ready}
            data-testid="attendance-process-btn"
          >
            {status === "loading" ? (
              <><Loader2 className="mr-2 h-4 w-4 animate-spin" /> Processing…</>
            ) : (
              <><FileSpreadsheet className="mr-2 h-4 w-4" /> Process &amp; Download</>
            )}
          </Button>
        </div>
      </Card>

      <div className="lg:col-span-2">
        {status === "idle" && (
          <Card className="flex h-full min-h-[260px] flex-col items-center justify-center rounded-md border-dashed border-slate-300 p-6 text-center">
            <FileSpreadsheet className="mb-3 h-8 w-8 text-slate-300" />
            <p className="text-sm text-slate-400">Results will appear here after processing.</p>
          </Card>
        )}

        {status === "loading" && (
          <Card className="flex h-full min-h-[260px] flex-col items-center justify-center rounded-md border-slate-200 p-6 text-center">
            <Loader2 className="mb-3 h-8 w-8 animate-spin text-blue-500" />
            <p className="text-sm text-slate-500">Parsing Teams export & updating tracker…</p>
          </Card>
        )}

        {status === "success" && result && (
          <Card className="rounded-md border-green-200 bg-white p-6" data-testid="attendance-success">
            <div className="flex items-center gap-2 text-green-600">
              <CheckCircle2 className="h-5 w-5" />
              <span className="font-semibold">Tracker updated</span>
            </div>
            <p className="mt-1 text-xs text-slate-500">{result.session_name} · {fmtDate(result.session_date)}</p>
            <SavedNotes d={result} />
            <div className="mt-4 grid grid-cols-3 gap-3 text-center">
              <Stat label="Enrolled" value={result.enrolled} />
              <Stat label="Present" value={result.present} className="text-green-600" />
              <Stat label="Absent" value={result.absent} className="text-red-600" />
            </div>
            <div className="mt-3 grid grid-cols-2 gap-3 text-center">
              <Stat label="Matched" value={result.matched} />
              <Stat label="Session Mins" value={result.session_minutes} />
            </div>

            {result.capped_by_schedule && (
              <p className="mt-3 text-xs text-blue-600" data-testid="attendance-capped-note">
                Session duration was capped to the scheduled length from the program's calendar —
                the Teams export reported a longer meeting than what was actually planned.
              </p>
            )}

            <Button className="mt-5 w-full bg-green-600 hover:bg-green-700" onClick={downloadFile} data-testid="attendance-download-btn">
              <Download className="mr-2 h-4 w-4" /> Download {result.fname}
            </Button>

            {result.absent_names?.length > 0 && (
              <div className="mt-4 rounded-md border border-red-200 bg-red-50 p-3" data-testid="attendance-absent">
                <div className="flex items-center gap-1.5 text-red-700">
                  <XCircle className="h-4 w-4" />
                  <span className="text-xs font-semibold">
                    {result.absent_names.length} absent — enrolled but not in today's Teams recording
                  </span>
                </div>
                <ul className="mt-1.5 max-h-32 space-y-0.5 overflow-y-auto text-xs text-red-700">
                  {result.absent_names.map((n) => <li key={n}>• {n}</li>)}
                </ul>
              </div>
            )}

            {result.uncertain?.length > 0 && (
              <div className="mt-4 rounded-md border border-amber-200 bg-amber-50 p-3">
                <div className="flex items-center gap-1.5 text-amber-700">
                  <AlertTriangle className="h-4 w-4" />
                  <span className="text-xs font-semibold">Uncertain matches — please double-check</span>
                </div>
                <ul className="mt-1.5 space-y-0.5 text-xs text-amber-700">
                  {result.uncertain.map((n) => <li key={n}>• {n}</li>)}
                </ul>
              </div>
            )}

            {result.needs_review?.length > 0 && (
              <div className="mt-3 rounded-md border border-blue-200 bg-blue-50 p-3" data-testid="attendance-needs-review">
                <div className="flex items-center gap-1.5 text-blue-800">
                  <AlertTriangle className="h-4 w-4" />
                  <span className="text-xs font-semibold">
                    {result.needs_review.length} marked absent — same first name as someone in the recording, please confirm
                  </span>
                </div>
                <ul className="mt-1.5 space-y-0.5 text-xs text-blue-800">
                  {result.needs_review.map((r) => <li key={r.name}>• {r.name} <span className="text-blue-500">(Teams: {r.candidate})</span></li>)}
                </ul>
              </div>
            )}

            {result.unmatched?.length > 0 && (
              <div className="mt-3 rounded-md border border-amber-200 bg-amber-50 p-3" data-testid="attendance-warnings">
                <div className="flex items-center gap-1.5 text-amber-700">
                  <AlertTriangle className="h-4 w-4" />
                  <span className="text-xs font-semibold">
                    {result.unmatched.length} name(s) in the Teams recording but not in the consolidated report
                  </span>
                </div>
                <ul className="mt-1.5 max-h-32 space-y-0.5 overflow-y-auto text-xs text-amber-700">
                  {result.unmatched.map((n) => <li key={n}>• {n}</li>)}
                </ul>
              </div>
            )}

            <Button variant="ghost" className="mt-3 w-full" onClick={reset} data-testid="attendance-reset-btn">
              <RotateCcw className="mr-2 h-4 w-4" /> Process another
            </Button>
          </Card>
        )}

        {status === "error" && (
          <Card className="rounded-md border-red-200 bg-red-50/50 p-6" data-testid="attendance-error">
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

async function detectDayDate(row, setDays) {
  try {
    const fd = new FormData();
    fd.append("teams", row.file);
    const r = await api.post("/attendance/detect-date", fd);
    setDays((d) => d.map((x) => (x.id === row.id
      ? { ...x, fileDate: r.data?.session_date || "", detecting: false }
      : x)));
  } catch (err) {
    console.debug("Session date auto-detect failed", err);
    setDays((d) => d.map((x) => (x.id === row.id ? { ...x, detecting: false } : x)));
  }
}

function BatchSessionTab() {
  const [tracker, setTracker] = useState(null);
  const [days, setDays] = useState([]); // EMPTY_ROW + {id, file, detecting}
  const pick = useProgramPick();
  const { programId, setProgramId } = pick;
  const cutoff = useThreshold(pick);
  const list = useAttendanceSessions(pick);
  const sessions = resolveRows(days, list.sessions);
  const [feedback, setFeedback] = useState(null);
  const [status, setStatus] = useState("idle");
  const [result, setResult] = useState(null);
  const [errorMsg, setErrorMsg] = useState("");
  const [blobUrl, setBlobUrl] = useState(null);

  const addFiles = (fileList) => {
    const files = Array.from(fileList || []);
    if (!files.length) return;
    const newRows = files.map((f) => ({
      ...EMPTY_ROW,
      id: `${f.name}-${f.lastModified}-${crypto.randomUUID()}`,
      file: f,
      detecting: true,
    }));
    setDays((d) => [...d, ...newRows]);
    newRows.forEach((row) => detectDayDate(row, setDays));
  };

  const updateDay = (id, patch) => setDays((d) => d.map((x) => (x.id === id ? { ...x, ...patch } : x)));
  const removeDay = (id) => setDays((d) => d.filter((x) => x.id !== id));

  const reset = () => {
    setStatus("idle");
    setResult(null);
    setErrorMsg("");
    setTracker(null);
    cutoff.reset();
    setDays([]);
    setProgramId("");
    setFeedback(null);
    if (blobUrl) URL.revokeObjectURL(blobUrl);
    setBlobUrl(null);
  };

  const allValid = pick.ready && tracker && days.length > 0 && !days.some((d) => d.detecting) && sessions.every((d) => d.ready);

  const submit = async () => {
    if (!allValid) {
      toast.error("Select a program with a schedule, upload a tracker, and choose the session for every file.");
      return;
    }
    setStatus("loading");
    setErrorMsg("");
    const fd = new FormData();
    fd.append("tracker", tracker);
    days.forEach((d, i) => {
      fd.append("teams_files", d.file);
      fd.append("session_names", sessions[i].name);
      fd.append("session_dates", sessions[i].date);
      fd.append("schedule_refs", sessions[i].ref);
      fd.append("replaces", sessions[i].replace ? "1" : "");
    });
    fd.append("threshold", String(cutoff.threshold));
    fd.append("program_id", programId);
    if (feedback) fd.append("feedback", feedback);
    try {
      const res = await api.post("/attendance/update-batch", fd, { responseType: "blob" });
      const info = JSON.parse(decodeURIComponent(res.headers["x-process-info"] || "%7B%7D"));
      const fname = decodeURIComponent(res.headers["x-output-filename"] || "updated_tracker.xlsx");
      const url = URL.createObjectURL(res.data);
      setBlobUrl(url);
      setResult({ ...info, fname });
      setStatus("success");
      setDays((d) => d.map((x) => ({ ...x, done: true, replace: false })));
      list.reload();
      toast.success(`${info.sessions_processed} day(s) consolidated into one tracker.`);
    } catch (e) {
      const msg = await extractErrorMessage(e, "Processing failed.");
      setErrorMsg(msg);
      setStatus("error");
      list.reload();
      toast.error(msg);
    }
  };

  const downloadFile = () => downloadBlob(blobUrl, result?.fname);

  return (
    <div className="grid grid-cols-1 gap-6 lg:grid-cols-5">
      <Card className="rounded-md border-slate-200 p-6 lg:col-span-3">
        <div className="space-y-5">
          <ProgramPicker
            pick={pick}
            testid="batch-program-select"
            hint="Saves every day to the program's records. Each day's scheduled length also caps its attendance calculation, so a meeting left running late doesn't skew the numbers."
          />
          <FileDrop id="batch-tracker-file" label="Existing Tracker Excel (.xlsx)" accept=".xlsx" file={tracker} onChange={setTracker} testid="batch-tracker-input" />

          <div>
            <Label className="label-caps">Teams Exports — one or more days</Label>
            <label
              htmlFor="batch-teams-files"
              className="mt-2 flex cursor-pointer items-center gap-3 rounded-md border border-dashed border-slate-300 bg-slate-50 px-4 py-4 transition-colors hover:border-slate-400"
            >
              <div className="flex h-9 w-9 items-center justify-center rounded-md border border-slate-200 bg-white">
                <Layers className="h-4 w-4 text-slate-400" />
              </div>
              <div className="min-w-0">
                <div className="text-sm font-medium text-slate-700">Click to add Teams exports</div>
                <div className="text-xs text-slate-400">.csv, .xlsx — select multiple at once, or add more later</div>
              </div>
              <input
                id="batch-teams-files"
                type="file"
                accept=".csv,.xlsx"
                multiple
                className="hidden"
                data-testid="batch-teams-input"
                onChange={(e) => { addFiles(e.target.files); e.target.value = ""; }}
              />
            </label>
          </div>

          {days.length > 0 && (
            <div className="space-y-2" data-testid="batch-day-list">
              {days.map((d, i) => (
                <div key={d.id} className="rounded-md border border-slate-200 bg-slate-50 p-3" data-testid="batch-day-row">
                  <div className="mb-2 flex items-center gap-2">
                    <FileSpreadsheet className="h-4 w-4 shrink-0 text-blue-500" />
                    <div className="min-w-0 flex-1 truncate text-xs text-slate-500" title={d.file.name}>{d.file.name}</div>
                    <span className="shrink-0 font-mono-data text-xs text-slate-500" data-testid="batch-day-date">
                      {d.detecting ? <Loader2 className="h-3.5 w-3.5 animate-spin text-blue-500" /> : fmtDate(d.fileDate) || "No date in the file"}
                    </span>
                    <Button
                      size="sm"
                      variant="ghost"
                      className="h-8 w-8 shrink-0 p-0 text-red-500 hover:text-red-600"
                      onClick={() => removeDay(d.id)}
                      aria-label={`Remove ${d.file.name}`}
                      data-testid="batch-day-remove"
                    >
                      <Trash2 className="h-4 w-4" />
                    </Button>
                  </div>
                  <SessionChoice id="batch-day" row={d} resolved={sessions[i]} list={list} onChange={(patch) => updateDay(d.id, patch)} />
                </div>
              ))}
            </div>
          )}

          <div className="rounded-md border border-slate-200 p-4">
            <div className="flex items-center gap-2">
              <MessageSquareText className="h-4 w-4 text-slate-500" />
              <Label className="label-caps">Feedback Export (optional)</Label>
            </div>
            <p className="mt-1 text-[11px] text-slate-400">
              Consolidate a raw feedback-form export into the tracker's Feedback sheet — the session date, module
              and mentor are looked up from the program's schedule, and dates already captured are skipped.
            </p>

            <div className="mt-3">
              <FileDrop
                id="batch-feedback-file"
                label="Feedback Export (.xlsx)"
                accept=".xlsx"
                file={feedback}
                onChange={setFeedback}
                testid="batch-feedback-input"
              />
            </div>
          </div>

          <ThresholdControl pick={pick} control={cutoff} id="batch">Applied to every day in this batch.</ThresholdControl>

          <Button
            className="w-full"
            onClick={submit}
            disabled={status === "loading" || !allValid}
            data-testid="batch-process-btn"
          >
            {status === "loading" ? (
              <><Loader2 className="mr-2 h-4 w-4 animate-spin" /> Consolidating {days.length} day(s)…</>
            ) : (
              <><FileSpreadsheet className="mr-2 h-4 w-4" /> Consolidate &amp; Download</>
            )}
          </Button>
        </div>
      </Card>

      <div className="lg:col-span-2">
        {status === "idle" && (
          <Card className="flex h-full min-h-[260px] flex-col items-center justify-center rounded-md border-dashed border-slate-300 p-6 text-center">
            <Layers className="mb-3 h-8 w-8 text-slate-300" />
            <p className="text-sm text-slate-400">
              Add a tracker and one or more Teams exports to consolidate several days into one tracker in a single pass.
            </p>
          </Card>
        )}

        {status === "loading" && (
          <Card className="flex h-full min-h-[260px] flex-col items-center justify-center rounded-md border-slate-200 p-6 text-center">
            <Loader2 className="mb-3 h-8 w-8 animate-spin text-blue-500" />
            <p className="text-sm text-slate-500">Appending each day to the tracker in chronological order…</p>
          </Card>
        )}

        {status === "success" && result && (
          <Card className="rounded-md border-green-200 bg-white p-6" data-testid="batch-success">
            <div className="flex items-center gap-2 text-green-600">
              <CheckCircle2 className="h-5 w-5" />
              <span className="font-semibold">{result.sessions_processed} day(s) consolidated</span>
            </div>

            <Button className="mt-5 w-full bg-green-600 hover:bg-green-700" onClick={downloadFile} data-testid="batch-download-btn">
              <Download className="mr-2 h-4 w-4" /> Download {result.fname}
            </Button>

            <div className="mt-4 space-y-3">
              {result.days?.map((d) => (
                <div key={`${d.session_name}-${d.session_date}`} className="rounded-md border border-slate-200 p-3" data-testid="batch-day-summary">
                  <div className="flex items-center justify-between text-sm font-medium text-slate-800">
                    <span className="truncate">{d.session_name}</span>
                    <span className="shrink-0 font-mono-data text-xs text-slate-400">{fmtDate(d.session_date)}</span>
                  </div>
                  <div className="mt-2 grid grid-cols-3 gap-2 text-center">
                    <Stat label="Enrolled" value={d.enrolled} />
                    <Stat label="Present" value={d.present} className="text-green-600" />
                    <Stat label="Absent" value={d.absent} className="text-red-600" />
                  </div>
                  <SavedNotes d={d} />
                  {d.unmatched?.length > 0 && (
                    <p className="mt-2 text-xs text-amber-700">
                      {d.unmatched.length} unmatched name(s) in this file.
                    </p>
                  )}
                  {d.needs_review?.length > 0 && (
                    <p className="mt-2 text-xs text-blue-700" data-testid="batch-day-needs-review">
                      {d.needs_review.length} marked absent but share a first name with a Teams participant — worth confirming:{" "}
                      {d.needs_review.map((r) => r.name).join(", ")}.
                    </p>
                  )}
                  {d.capped_by_schedule && (
                    <p className="mt-2 text-xs text-blue-600" data-testid="batch-day-capped-note">
                      Duration capped to this day's scheduled length.
                    </p>
                  )}
                </div>
              ))}
            </div>

            {result.feedback && (
              <div className="mt-4 rounded-md border border-slate-200 p-3" data-testid="batch-feedback-summary">
                <div className="flex items-center gap-1.5 text-sm font-medium text-slate-800">
                  <MessageSquareText className="h-4 w-4 text-slate-500" />
                  Feedback consolidation
                </div>
                <FeedbackSummary feedback={result.feedback} />
              </div>
            )}

            <Button variant="ghost" className="mt-3 w-full" onClick={reset} data-testid="batch-reset-btn">
              <RotateCcw className="mr-2 h-4 w-4" /> Process another batch
            </Button>
          </Card>
        )}

        {status === "error" && (
          <Card className="rounded-md border-red-200 bg-red-50/50 p-6" data-testid="batch-error">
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

function FeedbackOnlyTab() {
  const [tracker, setTracker] = useState(null);
  const [feedback, setFeedback] = useState(null);
  const pick = useProgramPick();
  const { programId, setProgramId } = pick;
  const [status, setStatus] = useState("idle"); // idle | loading | success | error
  const [result, setResult] = useState(null);
  const [errorMsg, setErrorMsg] = useState("");
  const [blobUrl, setBlobUrl] = useState(null);

  const reset = () => {
    setStatus("idle");
    setResult(null);
    setErrorMsg("");
    setTracker(null);
    setFeedback(null);
    setProgramId("");
    if (blobUrl) URL.revokeObjectURL(blobUrl);
    setBlobUrl(null);
  };

  const canSubmit = tracker && feedback && pick.ready;

  const submit = async () => {
    if (!canSubmit) {
      toast.error("Select a program with a schedule, then upload a tracker and a feedback export.");
      return;
    }
    setStatus("loading");
    setErrorMsg("");
    const fd = new FormData();
    fd.append("tracker", tracker);
    fd.append("feedback", feedback);
    fd.append("program_id", programId);
    try {
      const res = await api.post("/attendance/feedback-only", fd, { responseType: "blob" });
      const info = JSON.parse(decodeURIComponent(res.headers["x-process-info"] || "%7B%7D"));
      const fname = decodeURIComponent(res.headers["x-output-filename"] || "updated_tracker.xlsx");
      const url = URL.createObjectURL(res.data);
      setBlobUrl(url);
      setResult({ ...info, fname });
      setStatus("success");
      toast.success("Feedback consolidated into the tracker.");
    } catch (e) {
      const msg = await extractErrorMessage(e, "Processing failed.");
      setErrorMsg(msg);
      setStatus("error");
      toast.error(msg);
    }
  };

  const downloadFile = () => downloadBlob(blobUrl, result?.fname);

  return (
    <div className="grid grid-cols-1 gap-6 lg:grid-cols-5">
      <Card className="rounded-md border-slate-200 p-6 lg:col-span-3">
        <div className="space-y-5">
          <ProgramPicker
            pick={pick}
            testid="feedback-program-select"
            hint="Each submission's date, module and mentor are looked up from this program's schedule; dates already in the Feedback sheet are skipped. No attendance is calculated here."
          />
          <FileDrop id="fb-tracker-file" label="Existing Tracker Excel (.xlsx)" accept=".xlsx" file={tracker} onChange={setTracker} testid="feedback-tracker-input" />
          <FileDrop id="fb-feedback-file" label="Feedback Export (.xlsx)" accept=".xlsx" file={feedback} onChange={setFeedback} testid="feedback-feedback-input" />

          <Button
            className="w-full"
            onClick={submit}
            disabled={status === "loading" || !canSubmit}
            data-testid="feedback-process-btn"
          >
            {status === "loading" ? (
              <><Loader2 className="mr-2 h-4 w-4 animate-spin" /> Consolidating feedback…</>
            ) : (
              <><MessageSquareText className="mr-2 h-4 w-4" /> Consolidate &amp; Download</>
            )}
          </Button>
        </div>
      </Card>

      <div className="lg:col-span-2">
        {status === "idle" && (
          <Card className="flex h-full min-h-[260px] flex-col items-center justify-center rounded-md border-dashed border-slate-300 p-6 text-center">
            <MessageSquareText className="mb-3 h-8 w-8 text-slate-300" />
            <p className="text-sm text-slate-400">
              Fold a feedback-form export into a tracker's Feedback sheet — no Teams attendance needed.
            </p>
          </Card>
        )}

        {status === "loading" && (
          <Card className="flex h-full min-h-[260px] flex-col items-center justify-center rounded-md border-slate-200 p-6 text-center">
            <Loader2 className="mb-3 h-8 w-8 animate-spin text-blue-500" />
            <p className="text-sm text-slate-500">Matching submissions to the schedule & appending…</p>
          </Card>
        )}

        {status === "success" && result && (
          <Card className="rounded-md border-green-200 bg-white p-6" data-testid="feedback-success">
            <div className="flex items-center gap-2 text-green-600">
              <CheckCircle2 className="h-5 w-5" />
              <span className="font-semibold">Feedback consolidated</span>
            </div>

            {result.feedback && (
              <div className="mt-4" data-testid="feedback-only-summary">
                <FeedbackSummary feedback={result.feedback} />
              </div>
            )}

            <Button className="mt-5 w-full bg-green-600 hover:bg-green-700" onClick={downloadFile} data-testid="feedback-download-btn">
              <Download className="mr-2 h-4 w-4" /> Download {result.fname}
            </Button>
            <Button variant="ghost" className="mt-3 w-full" onClick={reset} data-testid="feedback-reset-btn">
              <RotateCcw className="mr-2 h-4 w-4" /> Process another
            </Button>
          </Card>
        )}

        {status === "error" && (
          <Card className="rounded-md border-red-200 bg-red-50/50 p-6" data-testid="feedback-error">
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

export default function Attendance() {
  return (
    <div data-testid="attendance-page">
      <header className="mb-8">
        <h1 className="font-display text-4xl font-bold tracking-tight text-slate-900">Attendance Tracker</h1>
        <p className="mt-1 text-sm text-slate-500">
          Append each session to your master tracker — preserving format, colors &amp; structure — from
          Microsoft Teams or the Nuveda platform.
        </p>
      </header>

      <Tabs defaultValue="teams">
        <TabsList className="mb-4" data-testid="attendance-platform-tabs">
          <TabsTrigger value="teams" data-testid="attendance-platform-teams">Teams Attendance</TabsTrigger>
          <TabsTrigger value="nuveda" data-testid="attendance-platform-nuveda">Nuveda Platform Attendance</TabsTrigger>
        </TabsList>

        <TabsContent value="teams">
          <Tabs defaultValue="single">
            <TabsList className="mb-6" data-testid="attendance-tabs">
              <TabsTrigger value="single" data-testid="attendance-tab-single">Single Session</TabsTrigger>
              <TabsTrigger value="batch" data-testid="attendance-tab-batch">Consolidate Multiple Days</TabsTrigger>
              <TabsTrigger value="feedback" data-testid="attendance-tab-feedback">Feedback Only</TabsTrigger>
            </TabsList>
            <TabsContent value="single"><SingleSessionTab /></TabsContent>
            <TabsContent value="batch"><BatchSessionTab /></TabsContent>
            <TabsContent value="feedback"><FeedbackOnlyTab /></TabsContent>
          </Tabs>
        </TabsContent>

        <TabsContent value="nuveda"><NuvedaAttendance /></TabsContent>
      </Tabs>
    </div>
  );
}
