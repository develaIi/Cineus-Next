import { it, expect } from "vitest";
import { avg, confidence } from "./logic";
import type { Entry } from "./client";
it("excludes missing scores", () => {
  expect(avg([null, 5.5, 6.5])).toBe(6);
  expect(avg([])).toBeNull();
});
it("uses external IDs first", () => {
  const x = {
    name: "a",
    kind: "tv",
    year: 1999,
    external: { TVmaze: "1" },
  } as unknown as Entry;
  expect(confidence(x, { ...x, name: "b" })).toBe(100);
  expect(confidence(x, { ...x, external: {} })).toBe(90);
});
