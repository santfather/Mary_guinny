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
