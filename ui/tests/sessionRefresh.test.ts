// @ts-nocheck
import assert from "node:assert/strict";
import test from "node:test";

import { sessionRefreshDelayMs, sessionRefreshDue } from "../src/sessionRefresh.ts";

test("cookie обновляется на 80% срока, не чаще раза в минуту", () => {
  assert.equal(sessionRefreshDelayMs(12 * 60 * 60), 12 * 60 * 60 * 800);
  assert.equal(sessionRefreshDelayMs(30), 60 * 1000);
});

test("без валидного срока — обновление через час", () => {
  for (const value of [undefined, null, "43200", 0, -5, Number.NaN]) {
    assert.equal(sessionRefreshDelayMs(value), 60 * 60 * 1000, String(value));
  }
});

test("срок обновления", () => {
  assert.equal(sessionRefreshDue(0, 1000), true);
  assert.equal(sessionRefreshDue(2000, 1000), false);
  assert.equal(sessionRefreshDue(2000, 2000), true);
});
