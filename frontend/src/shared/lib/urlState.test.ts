import { expect, test } from "vitest";
import { readParam, withParams } from "./urlState";

test("reads a parameter or null", () => {
  expect(readParam("?tab=all&x=1", "tab")).toBe("all");
  expect(readParam("", "tab")).toBeNull();
});

test("sets, changes and removes parameters", () => {
  expect(withParams("", { tab: "all" })).toBe("?tab=all");
  expect(withParams("?tab=all&status=open", { status: "closed" })).toBe("?tab=all&status=closed");
  expect(withParams("?tab=all&status=open", { status: null, tab: "" })).toBe("");
});
