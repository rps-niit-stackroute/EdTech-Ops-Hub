// A headline number with a label — the one tile style used on every page.
export default function StatTile({ label, value, hint, icon: Icon, tone = "text-slate-900", onClick, disabled, testid, accent }) {
  const clickable = !!onClick && !disabled;
  const base = `flex flex-col rounded-md border bg-white px-4 py-3 text-left ${accent ? `border-t-2 ${accent}` : ""}`;
  const body = (
    <>
      <div className="flex items-start justify-between gap-2">
        <div className={`font-display text-2xl font-bold ${tone}`} data-testid={testid && `${testid}-value`}>{value}</div>
        {Icon && <Icon className={`mt-1 h-4 w-4 shrink-0 ${tone === "text-slate-900" ? "text-slate-400" : tone}`} aria-hidden="true" />}
      </div>
      <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">{label}</div>
      {hint && <div className="mt-0.5 text-xs text-slate-500">{hint}</div>}
    </>
  );
  if (onClick) {
    return (
      <button type="button" disabled={disabled} onClick={() => clickable && onClick()} data-testid={testid}
        className={`${base} transition ${clickable ? "hover:-translate-y-0.5 hover:border-primary hover:shadow-sm" : "cursor-default"}`}>{body}</button>
    );
  }
  return <div className={base} data-testid={testid}>{body}</div>;
}
