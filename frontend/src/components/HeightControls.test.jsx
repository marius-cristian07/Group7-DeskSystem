import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import HeightControls from "./HeightControls.jsx";

const desk = { desk_id: "cd:fb:1a:53:fb:e6", min_height_mm: 680, max_height_mm: 1320 };

function renderControls(props = {}) {
  const onMove = props.onMove ?? vi.fn(() => Promise.resolve());
  render(<HeightControls desk={desk} sitHeightMm={720} standHeightMm={1100} busy={false} onMove={onMove} {...props} />);
  return onMove;
}

afterEach(cleanup);

describe("HeightControls", () => {
  it("Sit and Stand use the saved heights", async () => {
    const onMove = renderControls();

    fireEvent.click(screen.getByRole("button", { name: /Stand \(110\.0 cm\)/ }));
    await waitFor(() => expect(onMove).toHaveBeenCalledWith(1100));
    fireEvent.click(screen.getByRole("button", { name: /Sit \(72\.0 cm\)/ }));
    await waitFor(() => expect(onMove).toHaveBeenCalledWith(720));
  });

  it("every control is disabled while a batch is active", () => {
    const onMove = renderControls({ busy: true });

    for (const button of screen.getAllByRole("button")) expect(button.disabled).toBe(true);
    expect(screen.getByRole("spinbutton").disabled).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: /Stand/ }));
    expect(onMove).not.toHaveBeenCalled();
  });

  it("sends another height typed in the number field", async () => {
    const onMove = renderControls();

    fireEvent.change(screen.getByRole("spinbutton"), { target: { value: "950" } });
    fireEvent.click(screen.getByRole("button", { name: "Move" }));
    await waitFor(() => expect(onMove).toHaveBeenCalledWith(950));
  });

  it("refuses a height outside the desk range without sending it", () => {
    const onMove = renderControls();

    fireEvent.change(screen.getByRole("spinbutton"), { target: { value: "5000" } });
    fireEvent.submit(screen.getByRole("spinbutton").closest("form"));
    expect(onMove).not.toHaveBeenCalled();
    expect(screen.getByRole("alert").textContent).toContain("680 to 1320");
  });

  it("shows the server's reason when the move is refused", async () => {
    renderControls({ onMove: vi.fn(() => Promise.reject({ code: "desk_busy", message: "Desk is already moving." })) });

    fireEvent.click(screen.getByRole("button", { name: /Stand/ }));
    expect((await screen.findByRole("alert")).textContent).toBe("Desk is already moving.");
  });
});
