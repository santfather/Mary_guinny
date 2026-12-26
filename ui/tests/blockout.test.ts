// @ts-nocheck
import assert from "node:assert/strict";
import test from "node:test";

import { cameraEnd, defaultDraft, fromScene, matchesShot, toScene } from "../src/blockout.ts";

test("a still object gets one key, a moving one gets two", () => {
  const draft = defaultDraft();
  draft.objects[1].end = { position: [0.5, -1, 0], turn: 10 };
  const scene = toScene(draft);
  assert.equal(scene.objects[0].keys.length, 1);
  assert.deepEqual(scene.objects[1].keys.map((key) => key.t), [0, 1]);
  assert.deepEqual(scene.objects[1].keys[1].position, [0.5, -1, 0]);
  assert.equal("start" in scene.objects[0], false);
});

test("a scene survives the round trip through the editor", () => {
  const draft = defaultDraft();
  draft.portrait = true;
  draft.camera.end = cameraEnd(draft.camera.start, "right");
  const scene = toScene(draft);
  assert.deepEqual([scene.width, scene.height], [448, 832]);
  assert.deepEqual(toScene(fromScene(scene)), scene);
});

test("camera presets move the right way", () => {
  const start = { position: [0, -4, 1.5], look_at: [0, 0, 1], lens: 35 };
  assert.deepEqual(cameraEnd(start, "static"), start);
  assert.ok(cameraEnd(start, "push").position[1] > -4);
  assert.ok(cameraEnd(start, "pull").position[1] < -4);
  // Камера смотрит вдоль +Y, значит «вправо» — это +X.
  assert.deepEqual(cameraEnd(start, "right").position, [1.2, -4, 1.5]);
  assert.deepEqual(cameraEnd(start, "right").look_at, [1.2, 0, 1]);
  assert.deepEqual(cameraEnd(start, "left").position, [-1.2, -4, 1.5]);
  const [x, y] = cameraEnd(start, "orbit").position;
  assert.ok(Math.abs(Math.hypot(x, y) - 4) < 0.02 && x !== 0);
});

test("a blockout is outdated once the shot length or fps changes", () => {
  const item = { frames: 97, fps: 24 };
  assert.equal(matchesShot(item, { target_duration_frames: 97, timeline_fps: 24 }), true);
  assert.equal(matchesShot(item, { target_duration_frames: 73, timeline_fps: 24 }), false);
  assert.equal(matchesShot({ frames: 73, fps: 24 }, { target_duration_frames: null, timeline_fps: null }), true);
});
