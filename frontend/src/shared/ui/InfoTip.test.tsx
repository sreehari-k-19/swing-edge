import { fireEvent, render, screen } from "@testing-library/react";
import { expect, test } from "vitest";
import { InfoTip } from "./InfoTip";

test("tooltip opens on hover and focus, closes on Escape", () => {
  render(<InfoTip label="Stop">The price where the plan sells to limit a loss.</InfoTip>);
  const button = screen.getByRole("button", { name: "About: Stop" });
  expect(screen.queryByRole("tooltip")).toBeNull();
  fireEvent.mouseEnter(button);
  expect(screen.getByRole("tooltip")).toHaveTextContent("limit a loss");
  fireEvent.mouseLeave(button);
  expect(screen.queryByRole("tooltip")).toBeNull();
  fireEvent.focus(button);
  expect(screen.getByRole("tooltip")).toBeInTheDocument();
  fireEvent.keyDown(button, { key: "Escape" });
  fireEvent.blur(button);
  expect(screen.queryByRole("tooltip")).toBeNull();
});

test("click pins the tooltip for touch screens", () => {
  render(<InfoTip label="Result">Gain or loss so far.</InfoTip>);
  const button = screen.getByRole("button", { name: "About: Result" });
  fireEvent.click(button);
  expect(screen.getByRole("tooltip")).toBeInTheDocument();
  fireEvent.click(button);
  expect(screen.queryByRole("tooltip")).toBeNull();
});
