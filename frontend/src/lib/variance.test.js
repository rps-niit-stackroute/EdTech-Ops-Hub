import { varianceDays, varianceTone, varianceLabel, endSlipLabel } from "./variance";

describe("varianceDays", () => {
  test("held a day after the plan is +1", () => {
    expect(varianceDays("2026-12-18", "2026-12-17")).toBe(1);
  });
  test("on plan is 0 and earlier is negative", () => {
    expect(varianceDays("2026-12-17", "2026-12-17")).toBe(0);
    expect(varianceDays("2026-12-15", "2026-12-17")).toBe(-2);
  });
  test("crosses months, years and DST changes without drifting", () => {
    expect(varianceDays("2027-01-06", "2026-12-07")).toBe(30);
    expect(varianceDays("2027-04-01", "2027-03-01")).toBe(31);
  });
  test("missing or unreadable planned date gives null", () => {
    expect(varianceDays("2026-12-17", null)).toBeNull();
    expect(varianceDays("2026-12-17", "")).toBeNull();
    expect(varianceDays("2026-12-17", "soon")).toBeNull();
    expect(varianceDays("", "2026-12-17")).toBeNull();
  });
});

describe("labels", () => {
  test("session labels", () => {
    expect(varianceLabel(1)).toBe("1 day late");
    expect(varianceLabel(14)).toBe("14 days late");
    expect(varianceLabel(0)).toBe("On plan");
    expect(varianceLabel(-2)).toBe("2 days early");
    expect(varianceLabel(null)).toBe("No planned date");
  });
  test("tones", () => {
    expect([5, 0, -1, null].map(varianceTone)).toEqual(["late", "ok", "early", "none"]);
  });
  test("program end labels", () => {
    expect(endSlipLabel(15)).toBe("Ending 15 days late");
    expect(endSlipLabel(0)).toBe("Ending on plan");
    expect(endSlipLabel(-1)).toBe("Ending 1 day early");
    expect(endSlipLabel(null)).toBeNull();
  });
});
