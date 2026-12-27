// Two clients can run a program of the same name, so wherever one is picked it shows both.
export const programLabel = (p) => {
  const client = (p.client || "").trim();
  return client ? `${p.name} - ${client}` : p.name;
};

// For the box showing the choice: a long name wraps, as cutting it would lose the client at its end.
export const WRAP_NAME = "h-auto min-h-9 whitespace-normal text-left [&>span]:line-clamp-none [&>svg]:shrink-0";
