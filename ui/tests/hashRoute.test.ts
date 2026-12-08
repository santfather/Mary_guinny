// @ts-nocheck — тест запускается напрямую через `node --test` (type stripping).
import assert from "node:assert/strict";
import { test } from "node:test";

import { parseRoute } from "../src/hooks/useHashRoute.ts";

test("shot without tab keeps the old route shape", () => {
  assert.deepEqual(parseRoute("#/shots/abc"), { name: "shot", id: "abc" });
});

test("shot query tab is exposed and does not break the route", () => {
  assert.deepEqual(parseRoute("#/shots/abc?tab=lab"), { name: "shot", id: "abc", tab: "lab" });
});

test("query is stripped for other routes", () => {
  assert.deepEqual(parseRoute("#/projects?tab=x"), { name: "projects" });
});
