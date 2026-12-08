import assert from "node:assert/strict";
import test from "node:test";

import { attemptMetrics } from "../src/attemptMeta.ts";

const base = {
  id: "a", kind: "video", status: "completed", job_id: null,
  created_at: "2026-01-01T00:00:00Z", artifact_id: "x", artifact_content_url: "/x.mp4",
  composition_revision: null, visual_plan_revision: null, workflow_version: "wf",
  model_hash: "model", seed: 7, duration_s: 4.04,
  render_parameters: {
    width: 576, height: 1024, num_frames: 97, frame_rate: 24, preset: "safe",
    thermal: { peak_mem_mb: 16295, min_available_mb: 2100, swap_used_mb_peak: 800, max_pressure_level: 2 },
  },
};

test("attemptMetrics exposes stable rows and best direction", () => {
  const metrics = attemptMetrics(base);
  assert.equal(metrics.length, 12);
  assert.equal(metrics.find((m) => m.key === "peak")?.value, "16295 MB");
  assert.equal(metrics.find((m) => m.key === "peak")?.better, "lower");
  assert.equal(metrics.find((m) => m.key === "min")?.better, "higher");
  assert.equal(metrics.find((m) => m.key === "face")?.value, "—");
  assert.equal(metrics.find((m) => m.key === "resolution")?.value, "576×1024");
});

test("attemptMetrics never emits NaN/undefined", () => {
  const metrics = attemptMetrics({ ...base, duration_s: null, render_parameters: null });
  for (const metric of metrics) {
    assert.ok(!metric.value.includes("NaN"));
    assert.ok(!metric.value.includes("undefined"));
  }
});
