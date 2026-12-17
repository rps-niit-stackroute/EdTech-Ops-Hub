// Schedule variance: how many calendar days a session has moved from its planned date.
// Positive = running late (planned today, held tomorrow = +1), negative = earlier than
// planned, 0 = on plan, null = no planned date to compare against. Mirrors
// logic.session_variance_days on the backend.

const ISO = /^(\d{4})-(\d{2})-(\d{2})/;

function utcDay(iso) {
  const m = ISO.exec(iso || "");
  if (!m) return null;
  const t = Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
  return Number.isNaN(t) ? null : t / 86400000;
}

export function varianceDays(actualIso, plannedIso) {
  const a = utcDay(actualIso);
  const p = utcDay(plannedIso);
  if (a === null || p === null) return null;
  return a - p;
}

export function varianceTone(days) {
  if (days === null || days === undefined) return "none";
  if (days > 0) return "late";
  if (days < 0) return "early";
  return "ok";
}

const plural = (n) => `${n} day${n === 1 ? "" : "s"}`;

export function varianceLabel(days) {
  const tone = varianceTone(days);
  if (tone === "none") return "No planned date";
  if (tone === "ok") return "On plan";
  return tone === "late" ? `${plural(days)} late` : `${plural(-days)} early`;
}

// For the program as a whole: last session's date minus the last planned date
// (logic.variance_summary's end_slip_days), i.e. how much later it now finishes.
export function endSlipLabel(days) {
  const tone = varianceTone(days);
  if (tone === "none") return null;
  if (tone === "ok") return "Ending on plan";
  return tone === "late" ? `Ending ${plural(days)} late` : `Ending ${plural(-days)} early`;
}
