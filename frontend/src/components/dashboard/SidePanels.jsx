import { useState } from "react";
import { Button } from "@/components/ui/button";
import { fmtDate } from "@/lib/dates";
import { programLabel } from "@/lib/programs";
import Panel from "./Panel";

const Empty = ({ children }) => <p className="flex flex-1 items-center justify-center px-5 pb-10 pt-6 text-center text-sm text-muted-foreground">{children}</p>;

export function ComingUp({ sessions, programs, onOpen }) {
  return (
    <Panel title="Coming up" note="The next sessions, from today" testid="coming-up" className="h-full">
      {sessions.length === 0 ? <Empty>Nothing is scheduled from today on.</Empty> : (
        <ul className="pb-2">
          {sessions.map((s) => (
            <li key={`${s.program_id}-${s.ref}`}>
              <button type="button" onClick={() => onOpen(programs[s.program_id])} data-testid="coming-up-row"
                className="flex w-full items-start gap-3 px-5 py-2 text-left transition-colors hover:bg-accent">
                <span className="w-14 shrink-0 rounded-md bg-accent py-1 text-center text-xs font-semibold text-accent-foreground">
                  {fmtDate(s.date, { day: "numeric", month: "short" })}
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-sm font-medium text-foreground">{s.module || "Session"}</span>
                  <span className="block truncate text-xs text-muted-foreground">{[s.start_time, programLabel(programs[s.program_id])].filter(Boolean).join(" · ")}</span>
                  <span className="block truncate text-xs text-muted-foreground">{s.mentors.join(", ") || "No mentor yet"}</span>
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

const FIRST = 8;

export function Mentors({ mentors, month, onOpen }) {
  const [all, setAll] = useState(false);
  const most = mentors[0]?.hours || 1;
  const shown = all ? mentors : mentors.slice(0, FIRST);
  return (
    <Panel title="Mentors" note={`Hours in ${month}`} testid="mentors-panel" className="self-start">
      {mentors.length === 0 ? <Empty>No mentor has a session in {month}.</Empty> : (
        <ul className="pb-2">
          {shown.map((m) => (
            <li key={m.name}>
              <button type="button" onClick={() => onOpen(m)} className="w-full px-5 py-1.5 text-left transition-colors hover:bg-accent" data-testid="mentor-row">
                <span className="flex justify-between gap-3 text-sm">
                  <span className="truncate text-foreground">{m.name}</span>
                  <span className="shrink-0 text-xs text-muted-foreground"><span className="font-mono-data font-semibold text-foreground">{m.hours} h</span> · {m.sessions} session{m.sessions === 1 ? "" : "s"}</span>
                </span>
                <span className="mt-1 block h-1.5 rounded-full bg-chart-1" style={{ width: `${Math.max((100 * m.hours) / most, 1)}%` }} />
              </button>
            </li>
          ))}
        </ul>
      )}
      {mentors.length > FIRST && (
        <div className="mt-auto border-t px-5 py-2">
          <Button size="sm" variant="ghost" className="h-7 text-xs" onClick={() => setAll(!all)} data-testid="mentors-show-all">{all ? "Show fewer" : `Show all ${mentors.length}`}</Button>
        </div>
      )}
    </Panel>
  );
}
