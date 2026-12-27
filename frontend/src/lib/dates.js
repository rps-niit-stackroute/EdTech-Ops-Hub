// ISO dates ("2027-01-13") shown the way the rest of the tool does ("13 Jan 2027"),
// without a timezone moving them to the day before.
export function fmtDate(iso, options = { day: "2-digit", month: "short", year: "numeric" }) {
  const [y, m, d] = String(iso || "").slice(0, 10).split("-").map(Number);
  if (!y || !m || !d) return "";
  return new Date(Date.UTC(y, m - 1, d)).toLocaleDateString("en-GB", { ...options, timeZone: "UTC" });
}

export const MONTHS = ["January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December"];
