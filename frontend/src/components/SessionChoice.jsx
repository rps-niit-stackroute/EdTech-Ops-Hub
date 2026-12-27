import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { fmtDate } from "@/lib/dates";
import { NOT_ON_SCHEDULE, groupSessions } from "@/lib/sessionPick";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import {
  Select, SelectContent, SelectGroup, SelectItem, SelectLabel, SelectSeparator, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import { AlertTriangle } from "lucide-react";

const NONE = { programId: "", sessions: [], failed: false };

// The chosen program's sessions, with what attendance is already saved for each.
export function useAttendanceSessions(pick) {
  const { programId, ready } = pick;
  const [state, setState] = useState(NONE);

  const load = useCallback(() => {
    if (!ready) return undefined;
    let current = true;
    api.get(`/programs/${programId}/attendance-sessions`)
      .then((r) => { if (current) setState({ programId, sessions: r.data?.sessions || [], failed: false }); })
      .catch((err) => {
        console.error("Failed to load the program's sessions", err);
        if (current) setState({ programId, sessions: [], failed: true });
      });
    return () => { current = false; };
  }, [programId, ready]);
  useEffect(() => load(), [load]);

  // After a run: what's saved has changed, and so has the number beside My Workspace.
  const reload = useCallback(() => {
    load();
    window.dispatchEvent(new Event("workspace-changed"));
  }, [load]);

  // Until the new program's list arrives, the last program's sessions must not be offered.
  const fresh = ready && state.programId === programId;
  return { sessions: fresh ? state.sessions : [], loaded: fresh && !state.failed, failed: fresh && state.failed, reload };
}

function itemLabel(s) {
  const tail = s.saved ? " · saved" : (s.state === "not_needed" && " · not needed") || "";
  return `${fmtDate(s.date)} · ${s.module || "(no module name yet)"}${tail}`;
}

/**
 * Which session on the schedule a file belongs to, and whatever has to be settled first:
 * a date that doesn't match, a missing module name, or attendance that's already saved.
 */
export default function SessionChoice({ row, resolved, list, onChange, id }) {
  const { sessions, loaded, failed, reload } = list;
  const { ref, session, mismatch, saved, askName, extra, duplicate } = resolved;
  const choose = (value) => onChange({ ref: value, name: extra ? "" : row.name, dateChoice: null, replace: false, done: false });
  const savedText = saved && `${saved.present} of ${saved.enrolled} present${saved.saved_by ? `, saved by ${saved.saved_by}` : ""}`;

  return (
    <div className="space-y-2" data-testid={`${id}-session`}>
      <Select value={ref} onValueChange={choose} disabled={!loaded}>
        <SelectTrigger data-testid={`${id}-session-select`} aria-label="Session on the schedule">
          <SelectValue placeholder={loaded ? "Choose the session" : "Select the program first"} />
        </SelectTrigger>
        <SelectContent className="max-h-80">
          {groupSessions(sessions, row.fileDate).map((g) => (
            <SelectGroup key={g.label}>
              <SelectLabel className="text-[11px] uppercase tracking-wide text-slate-400">{g.label}</SelectLabel>
              {g.items.map((s) => <SelectItem key={s.ref} value={s.ref}>{itemLabel(s)}</SelectItem>)}
            </SelectGroup>
          ))}
          <SelectSeparator />
          <SelectItem value={NOT_ON_SCHEDULE}>Not on the schedule</SelectItem>
        </SelectContent>
      </Select>

      {failed && (
        <div className="flex items-center justify-between gap-3 rounded-md border border-red-200 bg-red-50 p-2.5 text-xs text-red-700" data-testid={`${id}-sessions-error`}>
          Couldn&apos;t load this program&apos;s sessions.
          <Button size="sm" variant="outline" className="h-7 text-xs" onClick={reload}>Try again</Button>
        </div>
      )}

      {loaded && !ref && row.fileDate && (
        <p className="text-xs text-amber-700" data-testid={`${id}-no-guess`}>
          {sessions.some((s) => !s.extra && s.date === row.fileDate)
            ? `There is more than one session on ${fmtDate(row.fileDate)}. Choose which one this file is for.`
            : `Nothing is on the schedule for ${fmtDate(row.fileDate)}. Choose the session this file is for.`}
        </p>
      )}

      {mismatch && (
        <div className="rounded-md border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800" data-testid={`${id}-mismatch`}>
          <p className="flex items-start gap-1.5">
            <AlertTriangle className="mt-px h-3.5 w-3.5 shrink-0" />
            <span>
              The file is from <b>{fmtDate(row.fileDate)}</b>, but this session is on the schedule for <b>{fmtDate(session.date)}</b>.
            </span>
          </p>
          <div className="mt-2 flex flex-wrap gap-2">
            {[["file", `Held on ${fmtDate(row.fileDate)}: move the session`],
              ["schedule", `Held on ${fmtDate(session.date)}: the file's date is wrong`]].map(([value, text]) => (
              <Button
                key={value}
                size="sm"
                variant="outline"
                className={`h-auto min-h-7 whitespace-normal py-1 text-left text-xs ${row.dateChoice === value ? "border-primary bg-primary text-white hover:bg-primary/90 hover:text-white" : ""}`}
                aria-pressed={row.dateChoice === value}
                onClick={() => onChange({ dateChoice: value })}
                data-testid={`${id}-date-${value}`}
              >
                {text}
              </Button>
            ))}
          </div>
        </div>
      )}

      {askName && (
        <div className="flex flex-wrap gap-2">
          <Input
            className="min-w-[10rem] flex-1"
            placeholder={extra ? "Session name" : "This session has no module name yet. Type it here"}
            aria-label="Session name"
            value={row.name}
            onChange={(e) => onChange({ name: e.target.value, replace: false })}
            data-testid={`${id}-session-name`}
          />
          {extra && (
            <Input
              type="date"
              className="w-40"
              aria-label="Session date"
              value={row.date || row.fileDate}
              onChange={(e) => onChange({ date: e.target.value, replace: false })}
              data-testid={`${id}-session-date`}
            />
          )}
        </div>
      )}
      {extra && (
        <p className="text-[11px] text-slate-500">
          It will be saved, but an administrator has to approve it before it counts.
        </p>
      )}

      {duplicate && (
        <p className="text-xs text-red-600" data-testid={`${id}-duplicate`}>Another file is already set to this session.</p>
      )}

      {saved && !duplicate && (
        <label className={`flex cursor-pointer items-start gap-2 rounded-md border p-2.5 text-xs ${row.done ? "border-slate-200 bg-slate-50 text-slate-600" : "border-amber-200 bg-amber-50 text-amber-800"}`} data-testid={`${id}-saved`}>
          <Checkbox
            className="mt-px"
            checked={row.replace}
            onCheckedChange={(v) => onChange({ replace: !!v })}
            data-testid={`${id}-replace`}
          />
          <span>
            {row.done
              ? "This file is saved. To run it again, tick here to replace what was saved."
              : <>Attendance is already saved for this session ({savedText}). <b>Replace</b> it with this file.</>}
          </span>
        </label>
      )}
    </div>
  );
}

// What processing changed besides adding a column.
export function SavedNotes({ d }) {
  const notes = [
    d.moved_from && ["blue", `Moved on the schedule from ${fmtDate(d.moved_from)} to ${fmtDate(d.session_date)}.`],
    (d.replaced_record || d.replaced_in_tracker) && ["blue", "Replaced the attendance that was there before."],
    d.same_day_columns?.length > 0 && ["amber",
      `The tracker also has ${d.same_day_columns.join(", ")} for the same day. If that is this same session under another name, delete that column.`],
  ].filter(Boolean);
  return notes.map(([tone, text]) => (
    <p key={text} className={`mt-2 text-xs ${tone === "amber" ? "text-amber-700" : "text-blue-700"}`} data-testid="saved-note">{text}</p>
  ));
}
