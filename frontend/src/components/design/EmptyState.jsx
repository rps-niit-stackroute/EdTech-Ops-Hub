import { Card } from "@/components/ui/card";

// What a list or page shows when there is nothing to show: a short line, a hint, maybe one action.
export default function EmptyState({ icon: Icon, title, hint, action, testid = "empty-state", compact = false }) {
  return (
    <Card className={`rounded-md border-dashed border-slate-300 bg-slate-50/50 text-center ${compact ? "p-6" : "p-10"}`} data-testid={testid}>
      {Icon && <Icon className="mx-auto mb-3 h-9 w-9 text-slate-300" />}
      <p className="text-sm font-medium text-slate-600">{title}</p>
      {hint && <p className="mt-1 text-xs text-slate-400">{hint}</p>}
      {action && <div className="mt-3">{action}</div>}
    </Card>
  );
}
