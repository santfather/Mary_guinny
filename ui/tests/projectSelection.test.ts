// @ts-nocheck — тест запускается напрямую через `node --test` (type stripping),
// вне `tsconfig.json` (`include: ["src"]`); `@types/node` в проект не добавлен.
import assert from "node:assert/strict";
import { test } from "node:test";

import {
  PROJECT_STORAGE_KEY,
  readStoredProjectId,
  selectProject,
  storeProjectId,
} from "../src/projectSelection.ts";
import type { StorageLike } from "../src/projectSelection.ts";

const MARY: { id: string; title: string; status: string } = {
  id: "b6810db7-87dd-400f-96b6-2d1a688d3b99",
  title: "Mary Studio",
  status: "active",
};
const NLB = {
  id: "a7a6629e-0000-4000-8000-000000000001",
  title: "The Nine Lives Band",
  status: "active",
};
const GNS = {
  id: "f5846f96-0000-4000-8000-000000000002",
  title: "Guinness Night Show",
  status: "active",
};

/** Подмена localStorage: тесты навигации не требуют DOM. */
function fakeStorage(initial: Record<string, string> = {}): StorageLike & {
  data: Map<string, string>;
} {
  const data = new Map(Object.entries(initial));
  return {
    data,
    getItem: (key) => data.get(key) ?? null,
    setItem: (key, value) => {
      data.set(key, value);
    },
    removeItem: (key) => {
      data.delete(key);
    },
  };
}

test("без сохранённого id выбирается проект по умолчанию", () => {
  const selection = selectProject({ projects: [NLB, MARY, GNS], storedId: "" });
  assert.equal(selection.project?.id, MARY.id);
  assert.equal(selection.storedIdValid, true);
});

test("reload: сохранённый проект восстанавливается из localStorage", () => {
  const storage = fakeStorage();
  storeProjectId(storage, NLB.id);
  assert.equal(storage.data.get(PROJECT_STORAGE_KEY), NLB.id);

  const storedId = readStoredProjectId(storage);
  const selection = selectProject({ projects: [MARY, GNS, NLB], storedId });
  assert.equal(selection.project?.id, NLB.id);
  assert.equal(selection.storedIdValid, true);
});

test("прямая ссылка на шот задаёт проект сущности, а не сохранённый", () => {
  const selection = selectProject({
    projects: [MARY, NLB, GNS],
    storedId: MARY.id,
    entityProjectId: GNS.id,
  });
  assert.equal(selection.project?.id, GNS.id);
});

test("прямая ссылка на серию NLB задаёт проект NLB", () => {
  const selection = selectProject({
    projects: [GNS, MARY, NLB],
    storedId: GNS.id,
    entityProjectId: NLB.id,
  });
  assert.equal(selection.project?.id, NLB.id);
});

test("неизвестный проект сущности не ломает выбор: берётся сохранённый", () => {
  const selection = selectProject({
    projects: [MARY, NLB],
    storedId: NLB.id,
    entityProjectId: "00000000-0000-4000-8000-000000000000",
  });
  assert.equal(selection.project?.id, NLB.id);
});

test("невалидный сохранённый id: fallback на проект по умолчанию и очистка", () => {
  const storage = fakeStorage({ [PROJECT_STORAGE_KEY]: "deleted-project" });
  const storedId = readStoredProjectId(storage);
  const selection = selectProject({ projects: [MARY, NLB], storedId });
  assert.equal(selection.storedIdValid, false);
  assert.equal(selection.project?.id, MARY.id);

  // хук очищает невалидный id, чтобы он не всплывал при следующем reload
  storeProjectId(storage, "");
  assert.equal(storage.data.has(PROJECT_STORAGE_KEY), false);
  assert.equal(readStoredProjectId(storage), "");
});

test("пока список проектов не загружен, проект не выбран и не подменяется", () => {
  const selection = selectProject({ projects: [], storedId: NLB.id, entityProjectId: null });
  assert.equal(selection.project, null);
});

test("асинхронная загрузка списка не переключает проект: порядок не важен", () => {
  const storedId = NLB.id;
  const first = selectProject({ projects: [MARY, NLB, GNS], storedId });
  const second = selectProject({ projects: [GNS, NLB, MARY], storedId });
  assert.equal(first.project?.id, NLB.id);
  assert.equal(second.project?.id, NLB.id);
});

test("выбор проекта сохраняется и переживает смену маршрута", () => {
  const storage = fakeStorage();
  storeProjectId(storage, GNS.id);
  // маршрут #/characters → #/shots: id читается тем же ключом
  const selection = selectProject({ projects: [MARY, NLB, GNS], storedId: readStoredProjectId(storage) });
  assert.equal(selection.project?.id, GNS.id);
});

test("недоступное хранилище не ломает выбор", () => {
  const broken: StorageLike = {
    getItem: () => {
      throw new Error("SecurityError");
    },
    setItem: () => {
      throw new Error("SecurityError");
    },
    removeItem: () => {
      throw new Error("SecurityError");
    },
  };
  assert.equal(readStoredProjectId(broken), "");
  assert.doesNotThrow(() => storeProjectId(broken, NLB.id));
  assert.equal(selectProject({ projects: [MARY], storedId: "" }).project?.id, MARY.id);
});
