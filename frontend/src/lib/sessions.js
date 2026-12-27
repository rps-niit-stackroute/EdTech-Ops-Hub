// How a classified session reads on All Programs and the dashboard: [label, text colour].
export function sessionStatus(s) {
  if (s.bucket === "not_counted") return ["Not counted", "text-slate-500"];
  if (s.bucket === "checking") return ["Needs checking", "text-amber-700"];
  if (s.bucket === "completed") return ["Completed", "text-emerald-700"];
  if (s.state === "missing") return ["Attendance missing", "text-red-700"];
  return [s.state === "today" ? "Today" : "Upcoming", "text-slate-500"];
}
