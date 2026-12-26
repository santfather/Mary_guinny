// @ts-nocheck
import assert from "node:assert/strict";
import test from "node:test";

import {
  MAX_REF_KEYFRAME_REFERENCES,
  toggleSelection,
  usableForRefKeyframe,
} from "../src/refKeyframe.ts";

test("selection keeps click order and caps at five", () => {
  let selected = [];
  for (const id of ["a", "b", "c", "d", "e", "f"]) selected = toggleSelection(selected, id);
  assert.equal(selected.length, MAX_REF_KEYFRAME_REFERENCES);
  assert.deepEqual(selected, ["a", "b", "c", "d", "e"]);
  assert.deepEqual(toggleSelection(selected, "b"), ["a", "c", "d", "e"]);
});

test("only draft/approved images are usable", () => {
  assert.equal(usableForRefKeyframe({ mime_type: "image/png", status: "draft" }), true);
  assert.equal(usableForRefKeyframe({ mime_type: "image/png", status: "approved" }), true);
  assert.equal(usableForRefKeyframe({ mime_type: "image/png", status: "rejected" }), false);
  assert.equal(usableForRefKeyframe({ mime_type: "audio/wav", status: "approved" }), false);
});

test("end keyframes: only completed role=end, newest first", async () => {
  const { endKeyframes, isEndKeyframe, startVideoSize } = await import("../src/refKeyframe.ts");
  const end = (id, created_at, status = "completed") => ({
    id, kind: "keyframe", status, created_at, render_parameters: { keyframe_role: "end" },
  });
  const attempts = [
    end("old", "2026-12-25T10:00:00Z"),
    { id: "start", kind: "keyframe", status: "completed", created_at: "2026-12-25T11:00:00Z",
      render_parameters: { video_width: 448, video_height: 832 } },
    end("new", "2026-12-25T12:00:00Z"),
    end("running", "2026-12-25T13:00:00Z", "running"),
    { id: "video", kind: "video", status: "completed", created_at: "2026-12-25T14:00:00Z",
      render_parameters: { keyframe_role: "end" } },
  ];
  assert.deepEqual(endKeyframes(attempts).map((a) => a.id), ["new", "old"]);
  assert.equal(isEndKeyframe(attempts[1]), false);
  assert.deepEqual(startVideoSize(attempts, "start"), { width: 448, height: 832 });
  assert.equal(startVideoSize(attempts, null), null);
});
