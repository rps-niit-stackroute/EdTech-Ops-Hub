import { Card } from "@/components/ui/card";

// Grey placeholders shaped like what is about to appear, instead of a spinner on a blank page.
export function Bar({ className = "" }) {
  return <div className={`animate-pulse rounded bg-slate-200/80 ${className}`} />;
}

export function HeaderSkeleton() {
  return (
    <div className="space-y-2" data-testid="skeleton-header">
      <Bar className="h-9 w-64" />
      <Bar className="h-4 w-96 max-w-full" />
    </div>
  );
}

export function TilesSkeleton({ count = 6 }) {
  return (
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6" data-testid="skeleton-tiles">
      {Array.from({ length: count }, (_, i) => (
        <div key={i} className="space-y-2 rounded-md border border-slate-200 bg-white px-4 py-3">
          <Bar className="h-7 w-12" /><Bar className="h-3 w-24" />
        </div>
      ))}
    </div>
  );
}

export function TableSkeleton({ rows = 6, cols = 6 }) {
  return (
    <Card className="overflow-hidden rounded-md border-slate-200" data-testid="skeleton-table">
      <div className="flex gap-4 border-b border-slate-100 px-4 py-3">
        {Array.from({ length: cols }, (_, i) => <Bar key={i} className="h-3 flex-1" />)}
      </div>
      {Array.from({ length: rows }, (_, r) => (
        <div key={r} className="flex gap-4 border-t border-slate-100 px-4 py-4">
          {Array.from({ length: cols }, (_, c) => <Bar key={c} className={`h-4 flex-1 ${c === 0 ? "max-w-[5rem]" : ""}`} />)}
        </div>
      ))}
    </Card>
  );
}

export function CardsSkeleton({ count = 4 }) {
  return (
    <div className="grid gap-4 xl:grid-cols-2" data-testid="skeleton-cards">
      {Array.from({ length: count }, (_, i) => (
        <Card key={i} className="space-y-3 rounded-md border-slate-200 p-4">
          <Bar className="h-5 w-48" /><Bar className="h-3 w-64 max-w-full" />
          <div className="flex gap-2"><Bar className="h-8 w-24" /><Bar className="h-8 w-32" /></div>
          <Bar className="h-16 w-full" />
        </Card>
      ))}
    </div>
  );
}

export function ChartsSkeleton({ count = 4 }) {
  return (
    <div className="grid gap-4 xl:grid-cols-2" data-testid="skeleton-charts">
      {Array.from({ length: count }, (_, i) => (
        <Card key={i} className="space-y-3 rounded-md border-slate-200 p-4"><Bar className="h-4 w-40" /><Bar className="h-52 w-full" /></Card>
      ))}
    </div>
  );
}

// A whole page's worth, for the moment before its data arrives.
export default function PageSkeleton({ tiles = 6, table = true, cards = 0, charts = 0, label = "Loading" }) {
  return (
    <div className="space-y-5" role="status" aria-busy="true" aria-label={label} data-testid="page-skeleton">
      <HeaderSkeleton />
      {tiles > 0 && <TilesSkeleton count={tiles} />}
      {cards > 0 && <CardsSkeleton count={cards} />}
      {charts > 0 && <ChartsSkeleton count={charts} />}
      {table && <TableSkeleton />}
    </div>
  );
}
