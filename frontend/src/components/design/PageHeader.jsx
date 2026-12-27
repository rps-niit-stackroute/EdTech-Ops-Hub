
// The top of every page, so titles, subtitles and actions always sit the same way.
export default function PageHeader({ title, subtitle, eyebrow, actions, children, testid = "page-header", titleTestid, eyebrowTestid = "header-eyebrow", subtitleTestid = "header-subtitle" }) {
  return (
    <header className="space-y-3" data-testid={testid}>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="flex min-w-0 gap-3">
          <div className="min-w-0">
            {eyebrow && <p className="text-xs font-semibold uppercase tracking-wider text-slate-400" data-testid={eyebrowTestid}>{eyebrow}</p>}
            <h1 className="font-display text-3xl font-bold tracking-tight text-slate-900 sm:text-4xl" data-testid={titleTestid}>{title}</h1>
            {subtitle && <p className="mt-1 text-sm text-slate-500" data-testid={subtitleTestid}>{subtitle}</p>}
          </div>
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2" data-testid="header-actions">{actions}</div>}
      </div>
      {children}
    </header>
  );
}
