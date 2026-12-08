// @ts-nocheck
import assert from "node:assert/strict";
import { test } from "node:test";

import { frameDuration, validateTrim } from "../src/trim.ts";

test("valid trim", () => {
  assert.equal(validateTrim(1, 3, 5, 1 / 24), null);
});
test("rejects end before start", () => {
  assert.match(validateTrim(3, 1, 5, 1 / 24), /конец/);
});
test("rejects beyond duration", () => {
  assert.match(validateTrim(1, 6, 5, 1 / 24), /длительности/);
});
test("rejects shorter than a frame", () => {
  assert.notEqual(validateTrim(1, 1.01, 5, 1 / 24), null);
});
test("fps policy", () => {
  assert.equal(frameDuration("24"), 1 / 24);
  assert.equal(frameDuration("30"), 1 / 30);
  assert.equal(frameDuration("source", 24), 1 / 24);
});
