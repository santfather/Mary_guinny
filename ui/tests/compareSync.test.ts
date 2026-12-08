// @ts-nocheck — node --test (type stripping)
import assert from "node:assert/strict";
import { test } from "node:test";

import { needsSync } from "../src/compareSync.ts";

test("does not seek small drift", () => {
  assert.equal(needsSync(1.0, 1.05), false);
});

test("seeks drift beyond 80ms", () => {
  assert.equal(needsSync(1.0, 1.09), true);
  assert.equal(needsSync(1.0, 0.85), true);
});

test("ignores non-finite values", () => {
  assert.equal(needsSync(Number.NaN, 1), false);
});
