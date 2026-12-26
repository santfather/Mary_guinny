// @ts-nocheck
import assert from "node:assert/strict";
import test from "node:test";

import { defaultDraft, fromScene, toScene, withMotion } from "../src/blockout.ts";
import { poseLines, sizeLabel, suggestedClips } from "../src/motion.ts";

const walk = { id: "quaternius_ual1/Walk_Loop", title: "идёт", action: "walk", source: "quaternius_ual1", species: "human", group: "human", size: null };
const cat = { id: "quaternius_animals2/cat/Walking", title: "кошка: идёт", action: "walk", source: "quaternius_animals2", species: "cat", group: "animal", size: 0.25 };
const pigeon = { ...cat, id: "pigeon_mujtaba/pigeon/flap", species: "pigeon", group: "bird", size: 0.33 };

test("every hero with a clip gets one, in prompt order", () => {
  assert.deepEqual(suggestedClips([{ clips: [] }]), []);
  assert.deepEqual(suggestedClips([{ clips: [cat, pigeon] }, { clips: [] }, { clips: [walk] }]), [cat, walk]);
});

test("a new animal brings its size and a bird its height, then a human gets them back", () => {
  const figure = defaultDraft().objects[0];
  const asCat = withMotion(figure, cat);
  assert.deepEqual([asCat.height, asCat.start.position[2]], [0.25, 0]);
  // Другое движение той же кошки не сбрасывает размер, который поправил человек.
  assert.equal(withMotion({ ...asCat, height: 0.3 }, { ...cat, id: "quaternius_animals2/cat/Idle" }).height, 0.3);
  const asBird = withMotion(asCat, pigeon);
  assert.deepEqual([asBird.height, asBird.end.position[2]], [0.33, 1.5]);
  const back = withMotion(asBird, null);
  assert.deepEqual([back.height, back.end.position[2]], [1.75, 0]);
  assert.equal(withMotion(figure, walk).height, figure.height);
  assert.equal(sizeLabel(pigeon), "Длина тела, м");
  assert.equal(sizeLabel(undefined), "Рост, м");
});

test("a library clip replaces the built-in gait and survives the round trip", () => {
  const draft = defaultDraft();
  draft.objects[0] = withMotion({ ...draft.objects[0], gait: "walk" }, walk);
  const scene = toScene(draft);
  assert.deepEqual([scene.objects[0].motion, scene.objects[0].gait], [{ clip: walk.id, speed: 1 }, "none"]);
  assert.deepEqual(toScene(fromScene(scene)), scene);
  assert.equal(withMotion(draft.objects[0], null).motion, null);
});

test("pose lines name bad frames only when the motion differs", () => {
  const figure = { name: "герой", seen_share: 1, close_share: 0.42, mean_error: 0.2, worst_frames: [4, 8] };
  assert.match(poseLines({ figures: [{ ...figure, status: "differs" }] })[0], /42%; хуже всего кадры 4, 8/);
  assert.doesNotMatch(poseLines({ figures: [{ ...figure, status: "close" }] })[0], /кадры 4/);
});
