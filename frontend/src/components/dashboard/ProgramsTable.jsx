import { useState } from "react";
import ProgressBar from "@/components/design/ProgressBar";
import { Button } from "@/components/ui/button";
import { fmtDate } from "@/lib/dates";
import { ArrowDown, ArrowUp } from "lucide-react";
import Panel from "./Panel";

const FIRST = 8;
const share = (p) => (p.total ? p.completed / p.total : -1);
// Each column's value to sort by, and the direction its first click gives.
const COLUMNS = [
  { id: "name", label: "Program", value: (p) => p.name.toLowerCase(), first: 1 },
  { id: "progress", label: "Sessions completed", value: share, first: -1 },
  { id: "missing", label: "Attendance missing", value: (p) => p.missing, first: -1, right: true },
  { id: "attendance", label: "Attendance", value: (p) => p.attendance_pct ?? -1, first: -1, right: true },
  { id: "next", label: "Next session", value: (p) => p.next?.date || "9999", first: 1 },
];

export default function ProgramsTable({ programs, onOpen }) {
  const [sort, setSort] = useState({ id: "missing", dir: -1 });
  const [all, setAll] = useState(false);
  const column = COLUMNS.find((c) => c.id === sort.id);
  const sorted = [...programs].sort((a, b) => {
    const [x, y] = [column.value(a), column.value(b)];
    return (x < y ? -1 : x > y ? 1 : 0) * sort.dir || a.name.localeCompare(b.name);
  });
  const shown = all ? sorted : sorted.slice(0, FIRST);
  const sortBy = (c) => setSort((s) => (s.id === c.id ? { id: c.id, dir: -s.dir } : { id: c.id, dir: c.first }));

  return (
    <Panel title="Programs" note="Each program's whole schedule. Click one to see its sessions." testid="programs-panel" className="h-full overflow-hidden">
      {programs.length === 0 ? <p className="px-5 pb-8 pt-4 text-center text-sm text-muted-foreground">No programs here yet.</p> : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-y bg-muted/60 text-xs text-muted-foreground">
                {COLUMNS.map((c) => (
                  <th key={c.id} className={`whitespace-nowrap px-3 py-2 font-medium first:pl-5 last:pr-5 ${c.right ? "text-right" : "text-left"}`}
                    aria-sort={sort.id === c.id ? (sort.dir > 0 ? "ascending" : "descending") : "none"}>
                    <button type="button" className="inline-flex items-center gap-1 hover:text-foreground" onClick={() => sortBy(c)} data-testid={`sort-${c.id}`}>
                      {c.label}
                      {sort.id === c.id && (sort.dir > 0 ? <ArrowUp className="h-3 w-3" /> : <ArrowDown className="h-3 w-3" />)}
                    </button>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {shown.map((p) => (
                <tr key={p.id} className="cursor-pointer border-b transition-colors last:border-0 hover:bg-accent" onClick={() => onOpen(p)} data-testid="dashboard-program">
                  <td className="px-3 py-2.5 pl-5">
                    <button type="button" className="text-left font-medium text-foreground hover:underline" onClick={(e) => { e.stopPropagation(); onOpen(p); }}>{p.name}</button>
                    <div className="text-xs text-muted-foreground">{p.client}</div>
                  </td>
                  <td className="w-44 px-3 py-2.5">
                    {p.total ? <><div className="mb-1 text-xs"><span className="font-mono-data">{p.completed} of {p.total}</span></div><ProgressBar {...p} /></>
                      : <span className="text-xs text-muted-foreground">No schedule yet</span>}
                  </td>
                  <td className={`px-3 py-2.5 text-right font-mono-data ${p.missing ? "font-semibold" : "text-muted-foreground"}`}>{p.missing}</td>
                  <td className="px-3 py-2.5 text-right font-mono-data">{p.attendance_pct === null ? <span className="text-muted-foreground">–</span> : `${p.attendance_pct}%`}</td>
                  <td className="whitespace-nowrap px-3 py-2.5 pr-5 text-xs">{p.next ? `${fmtDate(p.next.date)}, ${p.next.start_time}` : <span className="text-muted-foreground">None planned</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {programs.length > FIRST && (
        <div className="border-t px-5 py-2">
          <Button size="sm" variant="ghost" className="h-7 text-xs" onClick={() => setAll(!all)} data-testid="programs-show-all">{all ? "Show fewer" : `Show all ${programs.length}`}</Button>
        </div>
      )}
    </Panel>
  );
}
