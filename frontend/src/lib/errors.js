// The server's own message when it sent one that can be shown (validation errors are lists).
export function errorText(err, fallback) {
  const detail = err?.response?.data?.detail;
  return typeof detail === "string" ? detail : fallback;
}
