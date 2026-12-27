// Matching an attendance file to a session on the program's schedule. Used by the single,
// several-days and Nuveda forms, so all three ask the same questions.

export const NOT_ON_SCHEDULE = "extra";

// A file being matched. ref stays null until the person chooses; until then the best guess is used.
// done: this very file has just been saved, so the replace question is worded as a re-run.
export const EMPTY_ROW = { ref: null, fileDate: "", name: "", date: "", dateChoice: null, replace: false, done: false };

// Same rule as the server's module_key: case, spacing and punctuation don't matter.
export function moduleKey(name) {
  return (String(name || "").toLowerCase().match(/[\p{L}\p{N}_+#]+/gu) || []).join(" ");
}

// The session this file is probably for: the only one that day, or the only one that day
// still waiting for attendance. With any doubt it's left for the person to choose.
export function suggestRef(sessions, fileDate, taken = []) {
  if (!fileDate) return "";
  const that = sessions.filter((s) => !s.extra && s.date === fileDate && !taken.includes(s.ref));
  const waiting = that.filter((s) => !s.saved && s.state !== "not_needed" && !s.reserve);
  if (waiting.length === 1) return waiting[0].ref;
  return that.length === 1 ? that[0].ref : "";
}

export function groupSessions(sessions, fileDate) {
  const scheduled = sessions.filter((s) => !s.extra);
  const rest = scheduled.filter((s) => s.date !== fileDate);
  const done = (s) => s.saved || s.state === "not_needed";
  const newestFirst = (a, b) => b.date.localeCompare(a.date);
  return [
    { label: "On the file's date", items: scheduled.filter((s) => s.date === fileDate) },
    { label: "Attendance pending", items: rest.filter((s) => s.state === "missing").sort(newestFirst) },
    { label: "Today", items: rest.filter((s) => s.state === "today") },
    { label: "Upcoming", items: rest.filter((s) => s.state === "upcoming") },
    { label: "Already saved or not needed", items: rest.filter((s) => done(s)).sort(newestFirst) },
  ].filter((g) => g.items.length > 0);
}

// What each row comes to: which session, what will be saved, and what still has to be answered.
export function resolveRows(rows, sessions) {
  const known = new Set(sessions.filter((s) => !s.extra).map((s) => s.ref));
  const chosen = rows.map((r) => (r.ref === NOT_ON_SCHEDULE || known.has(r.ref) ? r.ref : null));
  const taken = chosen.filter(Boolean);
  const out = rows.map((row, i) => {
    let ref = chosen[i];
    if (!ref) {
      ref = suggestRef(sessions, row.fileDate, taken);
      if (ref) taken.push(ref);
    }
    if (ref === NOT_ON_SCHEDULE) {
      const name = row.name.trim();
      const date = row.date || row.fileDate;
      const saved = sessions.find((s) => s.date === date && moduleKey(s.module) === moduleKey(name))?.saved || null;
      return { ref, session: null, extra: true, name, date, saved, askName: true, mismatch: false,
        ready: !!name && !!date && (!saved || row.replace), replace: row.replace };
    }
    const session = sessions.find((s) => s.ref === ref && !s.extra) || null;
    if (!session) return { ref: "", session: null, extra: false, name: "", date: "", saved: null, askName: false, mismatch: false, ready: false, replace: false };
    const askName = !session.module;
    const name = session.module || row.name.trim();
    const mismatch = !!row.fileDate && row.fileDate !== session.date;
    const date = mismatch && row.dateChoice === "file" ? row.fileDate : session.date;
    return { ref, session, extra: false, name, date, saved: session.saved, askName, mismatch,
      ready: !!name && (!mismatch || !!row.dateChoice) && (!session.saved || row.replace), replace: row.replace };
  });
  const seen = {};
  out.forEach((r) => { if (r.name && r.date) { const k = `${r.date}|${moduleKey(r.name)}`; seen[k] = (seen[k] || 0) + 1; } });
  return out.map((r) => {
    const duplicate = !!r.name && !!r.date && seen[`${r.date}|${moduleKey(r.name)}`] > 1;
    return { ...r, duplicate, ready: r.ready && !duplicate };
  });
}
