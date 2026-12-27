import { useState } from "react";
import { Bar, BarChart, CartesianGrid, ReferenceArea, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Button } from "@/components/ui/button";
import { monthLabel } from "@/lib/dashboard";
import Panel from "./Panel";

// Drawn from the bottom up; the legend and table keep the same order.
const SERIES = [
  { key: "completed", label: "Completed", color: "hsl(var(--chart-1))" },
  { key: "missing", label: "Attendance missing", color: "hsl(var(--chart-2))" },
  { key: "upcoming", label: "Still to come", color: "hsl(var(--chart-3))" },
];

// A 2px gap between the parts of a bar, and only the part on top gets rounded corners.
function Segment({ x, y, width, height, fill, payload, series }) {
  if (!height || height <= 0) return null;
  const i = SERIES.findIndex((s) => s.key === series);
  const isTop = SERIES.slice(i + 1).every((s) => !payload[s.key]);
  const isBottom = SERIES.slice(0, i).every((s) => !payload[s.key]);
  const h = Math.max(isBottom ? height : height - 2, 1);
  const r = isTop ? Math.min(4, h) : 0;
  return <path fill={fill} d={`M${x},${y + h}V${y + r}q0,-${r} ${r},-${r}H${x + width - r}q${r},0 ${r},${r}V${y + h}Z`} />;
}

function MonthTooltip({ active, payload }) {
  const row = active && payload?.[0]?.payload;
  if (!row) return null;
  return (
    <div className="rounded-md border bg-popover px-3 py-2 text-xs text-popover-foreground shadow-md">
      <div className="mb-1 font-semibold">{monthLabel(row.month)}</div>
      {SERIES.map((s) => (
        <div key={s.key} className="flex items-center gap-2">
          <span className="h-2 w-2 rounded-sm" style={{ background: s.color }} />
          <span className="font-mono-data font-semibold">{row[s.key]}</span> {s.label}
        </div>
      ))}
    </div>
  );
}

function MonthsTable({ rows, month, onMonth }) {
  return (
    <div className="overflow-x-auto px-5 pb-4">
      <table className="w-full text-sm" data-testid="months-table">
        <thead>
          <tr className="border-b text-left text-xs text-muted-foreground">
            <th className="py-2 font-medium">Month</th>
            {SERIES.map((s) => <th key={s.key} className="py-2 text-right font-medium">{s.label}</th>)}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.month} className={`border-b last:border-0 ${r.month === month ? "bg-accent" : ""}`}>
              <td className="py-1.5"><button type="button" className="text-foreground hover:underline" onClick={() => onMonth(r.month)}>{monthLabel(r.month)}</button></td>
              {SERIES.map((s) => <td key={s.key} className="py-1.5 text-right font-mono-data">{r[s.key]}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function MonthsChart({ rows, month, onMonth }) {
  const [asTable, setAsTable] = useState(false);
  const chosen = rows.find((r) => r.month === month);
  return (
    <Panel title="Sessions by month" note="Click a month to switch the whole page to it. Sessions that still need checking aren't counted here."
      testid="months-chart" className="h-full"
      right={<Button size="sm" variant="ghost" className="h-7 text-xs" onClick={() => setAsTable(!asTable)} data-testid="months-as-table">{asTable ? "Show the chart" : "Show as a table"}</Button>}>
      {asTable ? <MonthsTable rows={rows} month={month} onMonth={onMonth} /> : (
        <>
          <div className="flex flex-wrap gap-x-4 gap-y-1 px-5 text-xs text-muted-foreground">
            {SERIES.map((s) => (
              <span key={s.key} className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm" style={{ background: s.color }} />{s.label}</span>
            ))}
          </div>
          <div className="min-h-[240px] flex-1 px-3 pb-3 pt-2">
            <ResponsiveContainer width="100%" height="100%" minHeight={240}>
              <BarChart data={rows} margin={{ top: 8, right: 8, left: -20, bottom: 0 }} className="cursor-pointer"
                onClick={(e) => e?.activePayload?.[0] && onMonth(e.activePayload[0].payload.month)}>
                <CartesianGrid stroke="hsl(var(--chart-grid))" vertical={false} />
                {chosen && <ReferenceArea x1={month} x2={month} fill="hsl(var(--accent))" fillOpacity={1} stroke="none" />}
                <XAxis dataKey="month" tickFormatter={(m) => monthLabel(m, true)} tickLine={false} axisLine={false} interval={0}
                  tick={{ fontSize: 11, fill: "hsl(var(--muted-foreground))" }} />
                <YAxis allowDecimals={false} tickLine={false} axisLine={false} tick={{ fontSize: 11, fill: "hsl(var(--muted-foreground))" }} />
                <Tooltip content={<MonthTooltip />} cursor={{ fill: "hsl(var(--muted-foreground))", fillOpacity: 0.1 }} />
                {SERIES.map((s) => (
                  <Bar key={s.key} dataKey={s.key} name={s.label} stackId="sessions" fill={s.color} maxBarSize={24} isAnimationActive={false}
                    shape={<Segment series={s.key} />} />
                ))}
              </BarChart>
            </ResponsiveContainer>
          </div>
        </>
      )}
    </Panel>
  );
}
