import { MONTHS } from "./dates";

// Months are "2026-12" throughout, so they sort, compare and match a date's start as they are.
export const monthOf = (iso) => iso.slice(0, 7);

export function shiftMonth(month, by) {
  const [y, m] = month.split("-").map(Number);
  const i = y * 12 + (m - 1) + by;
  return `${Math.floor(i / 12)}-${String((i % 12) + 1).padStart(2, "0")}`;
}

export function monthLabel(month, short = false) {
  const [y, m] = month.split("-").map(Number);
  return short ? MONTHS[m - 1].slice(0, 3) : `${MONTHS[m - 1]} ${y}`;
}

// What each session is counted as. "missing" and "upcoming" together are All Programs' "pending".
export function kindOf(s) {
  if (s.bucket !== "pending") return s.bucket;
  return s.state === "missing" ? "missing" : "upcoming";
}

export const KINDS = [
  { id: "completed", label: "Completed" },
  { id: "missing", label: "Attendance missing" },
  { id: "upcoming", label: "Still to come" },
  { id: "checking", label: "Needs checking" },
  { id: "not_counted", label: "Not counted" },
];

// In the total: what All Programs calls completed and pending.
export const isCounted = (s) => s.bucket === "completed" || s.bucket === "pending";
export const hasAttendance = (s) => s.state === "recorded" && s.enrolled > 0;
export const presentPct = (s) => Math.round((100 * s.present) / s.enrolled);
const round1 = (n) => Math.round(n * 10) / 10;

export function tally(sessions) {
  const t = { completed: 0, missing: 0, upcoming: 0, checking: 0, not_counted: 0, total: 0, hours: 0, saved: 0, attendance: null };
  let present = 0;
  let enrolled = 0;
  for (const s of sessions) {
    t[kindOf(s)] += 1;
    if (isCounted(s)) { t.total += 1; t.hours += s.hours; }
    if (hasAttendance(s)) { t.saved += 1; present += s.present; enrolled += s.enrolled; }
  }
  t.hours = round1(t.hours);
  if (enrolled) t.attendance = Math.round((100 * present) / enrolled);
  return t;
}

// One entry per mentor, most hours first. A co-mentored session counts for each of them.
export function byMentor(sessions) {
  const out = {};
  for (const s of sessions.filter(isCounted)) {
    for (const name of s.mentors) {
      const m = (out[name] ||= { name, hours: 0, sessions: 0 });
      m.hours += s.hours;
      m.sessions += 1;
    }
  }
  return Object.values(out).map((m) => ({ ...m, hours: round1(m.hours) }))
    .sort((a, b) => b.hours - a.hours || a.name.localeCompare(b.name));
}

export const CHART_MONTHS = 12;

// Twelve months: nine back and two ahead, moved along when the chosen month is outside that.
export function chartMonths(chosen, today) {
  let last = shiftMonth(today, 2);
  if (chosen > last) last = chosen;
  if (chosen < shiftMonth(last, 1 - CHART_MONTHS)) last = shiftMonth(chosen, CHART_MONTHS - 1);
  return Array.from({ length: CHART_MONTHS }, (_, i) => shiftMonth(last, i + 1 - CHART_MONTHS));
}

export function trend(sessions, months) {
  const rows = Object.fromEntries(months.map((month) => [month, { month, label: monthLabel(month, true), completed: 0, missing: 0, upcoming: 0 }]));
  for (const s of sessions) {
    const row = rows[monthOf(s.date)];
    if (row && isCounted(s)) row[kindOf(s)] += 1;
  }
  return months.map((m) => rows[m]);
}

// Where to point someone looking at a month with nothing in it: the next month that has
// sessions, or else the last one that did.
export function nearestMonth(sessions, month) {
  const months = [...new Set(sessions.map((s) => monthOf(s.date)))].sort();
  return months.find((m) => m > month) || months.filter((m) => m < month).pop() || null;
}

// "/dashboard" filters: a client, a program, both or neither.
export const inFilter = (p, { client, program }) => (!client || p.client === client) && (!program || p.id === program);
