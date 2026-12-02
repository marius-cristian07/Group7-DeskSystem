import { describe, expect, it } from "vitest";
import { deskState, formatHeight } from "./deskState.js";

function desk(overrides = {}) {
  return {
    faults: [],
    connectivity: "online",
    stale: false,
    posture: "sitting",
    ...overrides,
  };
}

describe("deskState", () => {
  it("fault wins over everything else", () => {
    const state = deskState(
      desk({ faults: ["anti_collision"], connectivity: "offline", stale: true, posture: "moving" }),
    );
    expect(state.key).toBe("fault");
    expect(state.label).toBe("Fault");
  });

  it("offline wins over unknown, stale and posture", () => {
    expect(deskState(desk({ connectivity: "offline", stale: true, posture: "moving" })).key).toBe(
      "offline",
    );
  });

  it("unknown connectivity is unknown", () => {
    expect(deskState(desk({ connectivity: "unknown", posture: "unknown" })).key).toBe("unknown");
  });

  it("a stale online desk is unknown, even if it was moving", () => {
    expect(deskState(desk({ stale: true, posture: "moving" })).key).toBe("unknown");
  });

  it("moving wins over standing and sitting", () => {
    expect(deskState(desk({ posture: "moving" })).key).toBe("moving");
  });

  it("standing", () => {
    expect(deskState(desk({ posture: "standing" })).key).toBe("standing");
  });

  it("sitting", () => {
    expect(deskState(desk({ posture: "sitting" })).key).toBe("sitting");
  });

  it("every state has a text label and a symbol", () => {
    for (const overrides of [
      { faults: ["status_fault"] },
      { connectivity: "offline" },
      { connectivity: "unknown" },
      { posture: "moving" },
      { posture: "standing" },
      {},
    ]) {
      const state = deskState(desk(overrides));
      expect(state.label).not.toBe("");
      expect(state.symbol).not.toBe("");
    }
  });
});

describe("formatHeight", () => {
  it("shows centimetres with one decimal", () => {
    expect(formatHeight(720)).toBe("72.0 cm");
    expect(formatHeight(1105)).toBe("110.5 cm");
  });

  it("shows a dash without a height", () => {
    expect(formatHeight(null)).toBe("—");
  });
});
