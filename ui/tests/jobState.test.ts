// @ts-nocheck
import assert from "node:assert/strict";
import test from "node:test";

import {
  canCancelJob,
  canRetryJob,
  isActiveJob,
  isRecoveryRequired,
  isTerminalJob,
  jobStatusHint,
} from "../src/jobState.ts";

test("active statuses poll; lease_expired is terminal/recoverable", () => {
  for (const status of ["pending", "leased", "running", "retry_wait", "cancel_requested"]) {
    assert.equal(isActiveJob(status), true, status);
  }
  assert.equal(isActiveJob("lease_expired"), false);
  assert.equal(isTerminalJob("lease_expired"), true);
  assert.equal(isRecoveryRequired("lease_expired"), true);
  assert.equal(isRecoveryRequired("running"), false);
});

test("cancel only in allowed states", () => {
  assert.equal(canCancelJob("pending"), true);
  assert.equal(canCancelJob("running"), true);
  assert.equal(canCancelJob("cancel_requested"), false);
  assert.equal(canCancelJob("completed"), false);
  assert.equal(canCancelJob("failed"), false);
});

test("retry only failed/cancelled/lease_expired and attempts left", () => {
  assert.equal(canRetryJob("failed", 1, 3), true);
  assert.equal(canRetryJob("cancelled", 1, 3), true);
  assert.equal(canRetryJob("lease_expired", 1, 3), true);
  assert.equal(canRetryJob("failed", 3, 3), false);
  assert.equal(canRetryJob("running", 1, 3), false);
  assert.equal(canRetryJob("completed", 1, 3), false);
});

test("hints distinguish recovery from normal running", () => {
  assert.match(jobStatusHint("cancel_requested") ?? "", /не прерывается/);
  assert.match(jobStatusHint("lease_expired") ?? "", /retry/);
  assert.equal(jobStatusHint("running"), null);
});
