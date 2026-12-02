import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import DeskTile from "./DeskTile.jsx";

function desk(overrides = {}) {
  return {
    desk_id: "cd:fb:1a:53:fb:e6",
    name: "DESK 4486",
    height_mm: 720,
    posture: "sitting",
    connectivity: "online",
    stale: false,
    faults: [],
    ...overrides,
  };
}

function renderTile(data) {
  return render(<DeskTile desk={data} selected={false} onSelect={() => {}} />);
}

afterEach(cleanup);

describe("DeskTile", () => {
  it("shows a fault as text, not only colour", () => {
    renderTile(desk({ faults: ["anti_collision"] }));

    const tile = screen.getByRole("button");
    expect(tile.textContent).toContain("Fault");
    expect(tile.textContent).toContain("⚠");
    expect(tile.textContent).toContain("DESK 4486");
  });

  it("an offline desk keeps its last height, marked as old", () => {
    renderTile(desk({ connectivity: "offline", posture: "unknown" }));

    const tile = screen.getByRole("button");
    expect(tile.textContent).toContain("Offline");
    expect(tile.textContent).toContain("72.0 cm");
    expect(tile.textContent).toContain("(last known)");
  });

  it("a desk with a fresh reading has no old marker", () => {
    renderTile(desk({ height_mm: 1100, posture: "standing" }));

    const tile = screen.getByRole("button");
    expect(tile.textContent).toContain("110.0 cm");
    expect(tile.textContent).toContain("Standing");
    expect(tile.textContent).not.toContain("(last known)");
  });
});
