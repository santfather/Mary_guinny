// @ts-nocheck
import assert from "node:assert/strict";
import { test } from "node:test";

import { statusLabel, statusTone } from "../src/labels.ts";

test("final status labels", () => {
  assert.equal(statusLabel("leased"), "Взят в работу");
  assert.equal(statusLabel("lease_expired"), "Воркер пропал");
  assert.equal(statusLabel("cancel_requested"), "Отменяется");
  assert.equal(statusLabel("stopping"), "Останавливается");
  assert.equal(statusLabel("retry_wait"), "Ждёт повтора");
});
test("working statuses are info", () => {
  for (const status of ["running", "leased", "pending", "prompt_ready"]) assert.equal(statusTone(status), "info");
  assert.equal(statusTone("changes_requested"), "warn");
  assert.equal(statusTone("retry_wait"), "warn");
});
