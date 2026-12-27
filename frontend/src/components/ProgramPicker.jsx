import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { programLabel, WRAP_NAME } from "@/lib/programs";
import { Label } from "@/components/ui/label";
import { Button } from "@/components/ui/button";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import { AlertTriangle, ExternalLink } from "lucide-react";

// Every attendance flow must be tied to a program whose schedule is already in the
// tool (the server enforces the same rule), so the pick and its checks live here.
export function useProgramPick() {
  const [programs, setPrograms] = useState([]);
  // A link from My Workspace names the program ("/attendance?program=...").
  const [programId, setProgramId] = useState(() => new URLSearchParams(window.location.search).get("program") || "");
  const [failed, setFailed] = useState(false);
  const [loaded, setLoaded] = useState(false);

  const load = useCallback(() => {
    api.get("/meta")
      .then((r) => { setPrograms((r.data.programs || []).filter((p) => p.mine !== false)); setLoaded(true); setFailed(false); })
      .catch((err) => { console.error("Failed to load programs", err); setFailed(true); });
  }, []);
  useEffect(() => { load(); }, [load]);

  const program = programs.find((p) => p.id === programId);
  const needsSchedule = program?.has_schedule === false;

  // The schedule is uploaded in another tab (so files already chosen here aren't lost):
  // look again when the user comes back.
  useEffect(() => {
    if (!needsSchedule) return undefined;
    window.addEventListener("focus", load);
    return () => window.removeEventListener("focus", load);
  }, [needsSchedule, load]);

  return { programs, programId, setProgramId, program, needsSchedule, failed, loaded, load,
    ready: !!program && !needsSchedule };
}

export default function ProgramPicker({ pick, testid, hint }) {
  const { programs, programId, setProgramId, program, needsSchedule, failed, loaded, load } = pick;
  return (
    <div>
      <Label className="label-caps">Program (required)</Label>
      <Select value={programId} onValueChange={setProgramId}>
        <SelectTrigger className={`mt-2 ${WRAP_NAME}`} data-testid={testid}>
          <SelectValue placeholder="Select the program first" />
        </SelectTrigger>
        <SelectContent>
          {programs.map((p) => <SelectItem key={p.id} value={p.id}>{programLabel(p)}</SelectItem>)}
        </SelectContent>
      </Select>
      <p className="mt-1 text-[11px] text-slate-400">{hint}</p>

      {loaded && !failed && programs.length === 0 && (
        <p className="mt-2 text-xs text-amber-700" data-testid="program-none">
          No programs are assigned to you yet. Create one in Programs, or ask an administrator to assign it to you.
        </p>
      )}

      {failed && (
        <div className="mt-2 flex items-center justify-between gap-3 rounded-md border border-red-200 bg-red-50 p-3 text-xs text-red-700" data-testid="program-load-error">
          Couldn&apos;t load the program list.
          <Button size="sm" variant="outline" className="h-7 text-xs" onClick={load}>Try again</Button>
        </div>
      )}

      {needsSchedule && (
        <div className="mt-2 rounded-md border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800" data-testid="program-needs-schedule">
          <div className="flex items-center gap-1.5 font-semibold">
            <AlertTriangle className="h-4 w-4 shrink-0" /> {programLabel(program)} has no schedule yet
          </div>
          <p className="mt-1">
            Upload its schedule first, then come back here. The files you&apos;ve chosen stay as they are.
          </p>
          <div className="mt-2 flex flex-wrap gap-2">
            <Button asChild size="sm" variant="outline" className="h-7 text-xs">
              <a href={`/programs?program=${encodeURIComponent(program.id)}`} target="_blank" rel="noreferrer" data-testid="program-upload-schedule-link">
                <ExternalLink className="mr-1.5 h-3.5 w-3.5" /> Upload schedule
              </a>
            </Button>
            <Button size="sm" variant="ghost" className="h-7 text-xs" onClick={load} data-testid="program-recheck-btn">
              Check again
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
