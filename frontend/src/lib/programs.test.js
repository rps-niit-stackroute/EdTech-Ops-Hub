import { programLabel } from "./programs";

test("a program is shown with its client, when it has one", () => {
  expect(programLabel({ name: "Batch 1", client: "Acme " })).toBe("Batch 1 - Acme");
  expect(programLabel({ name: "Batch 1", client: "" })).toBe("Batch 1");
  expect(programLabel({ name: "Batch 1" })).toBe("Batch 1");
});
