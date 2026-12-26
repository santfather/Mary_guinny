// @ts-nocheck
import assert from "node:assert/strict";
import test from "node:test";

import { defaultDraft, fromScene, toScene, withMotion } from "../src/blockout.ts";
import { poseLines, suggestedClip } from "../src/motion.ts";

const walk = { id: "quaternius_ual1/Walk_Loop", title: "идёт", action: "walk", source: "quaternius_ual1" };

test("only a human match suggests a clip for the figure", () => {
  assert.equal(suggestedClip([{ group: "animal", clips: [] }]), null);
  assert.equal(suggestedClip([{ group: "animal", clips: [] }, { group: "human", clips: [walk] }]), walk);
});

test("a library clip replaces the built-in gait and survives the round trip", () => {
  const draft = defaultDraft();
  draft.objects[0] = withMotion({ ...draft.objects[0], gait: "walk" }, walk.id);
  const scene = toScene(draft);
  assert.deepEqual([scene.objects[0].motion, scene.objects[0].gait], [{ clip: walk.id, speed: 1 }, "none"]);
  assert.deepEqual(toScene(fromScene(scene)), scene);
  assert.equal(withMotion(draft.objects[0], "").motion, null);
});

test("pose lines name bad frames only when the motion differs", () => {
  const figure = { name: "герой", seen_share: 1, close_share: 0.42, mean_error: 0.2, worst_frames: [4, 8] };
  assert.match(poseLines({ figures: [{ ...figure, status: "differs" }] })[0], /42%; хуже всего кадры 4, 8/);
  assert.doesNotMatch(poseLines({ figures: [{ ...figure, status: "close" }] })[0], /кадры 4/);
});
