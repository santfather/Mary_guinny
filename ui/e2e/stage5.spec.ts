import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";

import { expect, test } from "@playwright/test";

const API = process.env.MARY_E2E_API_URL || "http://127.0.0.1:8001";
const TOKEN = process.env.MARY_E2E_TOKEN || "stage5-api-token-0123456789";
const WORKER = process.env.MARY_E2E_WORKER_TOKEN || "stage5-worker-token-0123456789";
const FIXTURES = process.env.MARY_E2E_FIXTURES || "/tmp/mary-stage5-fixtures";
const STAMP = Date.now().toString(36);
const PROJECT_TITLE = `Stage5 E2E ${STAMP}`;
const CHARACTER_NAME = `Stage5 Cat ${STAMP}`;
const PROMPT_V1 = "stage5 motion prompt v1";
const PROMPT_V2 = "stage5 motion prompt v2";

test("Stage 5 browser acceptance: lifecycle, jobs, review, export", async ({
  page,
  request,
}) => {
  test.setTimeout(240_000);
  const dialogs: string[] = [];
  page.on("dialog", async (dialog) => {
    dialogs.push(dialog.message());
    await dialog.accept();
  });

  async function apiJson(path: string, init: Record<string, unknown> = {}) {
    const response = await request.fetch(`${API}${path}`, {
      ...init,
      headers: {
        "X-Mary-Token": TOKEN,
        "Content-Type": "application/json",
        ...((init.headers as Record<string, string> | undefined) ?? {}),
      },
    });
    if (!response.ok()) {
      throw new Error(`${init.method ?? "GET"} ${path}: ${response.status()} ${await response.text()}`);
    }
    return response.json();
  }

  async function workerJson(path: string, body: object) {
    const response = await request.post(`${API}${path}`, {
      headers: {
        "X-Worker-Token": WORKER,
        "Content-Type": "application/json",
      },
      data: JSON.stringify(body),
    });
    if (!response.ok()) {
      throw new Error(`worker ${path}: ${response.status()} ${await response.text()}`);
    }
    return response.json();
  }

  async function completeMockRender(shotId: string) {
    const job = await workerJson("/api/worker/claim", {
      worker_name: "stage5-mock",
      lease_seconds: 60,
    });
    expect(job).not.toBeNull();
    const clip = readFileSync(`${FIXTURES}/clip.mp4`);
    const digest = createHash("sha256").update(clip).digest("hex");
    const upload = await request.post(
      `${API}/api/worker/jobs/${job.job_id}/artifacts?worker_name=stage5-mock&kind=video`,
      {
        headers: {
          "X-Worker-Token": WORKER,
          "Content-Type": "video/mp4",
          "X-Content-SHA256": digest,
        },
        data: clip,
      },
    );
    expect(upload.ok()).toBeTruthy();
    await workerJson(`/api/worker/jobs/${job.job_id}/complete`, {
      worker_name: "stage5-mock",
      duration_s: 1.0,
      native_fps: 24,
      parameters: { width: 64, height: 64 },
    });
    return job.job_id as string;
  }

  // 1. Project + character through UI.
  await page.goto("/#/projects");
  await page.getByRole("button", { name: "Новый проект" }).click();
  await page.getByRole("heading", { name: "Новый проект" }).waitFor();
  await page.getByLabel("Название", { exact: true }).fill(PROJECT_TITLE);
  await page.getByRole("button", { name: "Создать", exact: true }).click();
  const projectCard = page.locator("article.card").filter({ hasText: PROJECT_TITLE });
  await expect(projectCard).toBeVisible();
  await projectCard.getByRole("button", { name: /Выбрать|Текущий/ }).click();
  await expect(page.getByRole("heading", { name: "Персонажи" })).toBeVisible();

  await page.getByRole("button", { name: "Персонаж", exact: true }).click();
  await page.getByLabel("Имя").fill(CHARACTER_NAME);
  await page.getByRole("button", { name: "Создать", exact: true }).click();
  await expect(page.getByRole("heading", { name: CHARACTER_NAME })).toBeVisible();

  const projects = await apiJson("/api/projects");
  const project = projects.find((item: { title: string }) => item.title === PROJECT_TITLE);
  expect(project).toBeTruthy();
  const characters = await apiJson(`/api/projects/${project.id}/characters`);
  const character = characters.find((item: { name: string }) => item.name === CHARACTER_NAME);
  expect(character).toBeTruthy();

  // 2. Scene/shot create + edit through UI.
  await page.goto("/#/shots");
  await page.getByRole("button", { name: "Сцена", exact: true }).click();
  await page.getByRole("heading", { name: "Новая сцена" }).waitFor();
  await page.getByLabel("Название", { exact: true }).fill("Stage5 Scene");
  await page.getByRole("button", { name: "Создать сцену" }).click();
  await expect(page.getByRole("heading", { name: /Сцена 1/ })).toBeVisible();
  await page.getByRole("button", { name: "Переименовать сцену 1" }).click();
  await page.getByLabel("Название сцены").fill("Stage5 Scene Edited");
  await page.getByRole("button", { name: "Переименовать", exact: true }).click();
  await expect(page.getByRole("heading", { name: /Stage5 Scene Edited/ })).toBeVisible();
  await page.getByRole("button", { name: "Шот", exact: true }).click();
  await page.getByLabel("Кадры").fill("73");
  await page.getByLabel("FPS").fill("24");
  await page.getByRole("button", { name: "Добавить шот" }).click();
  await page.getByRole("link", { name: /Шот 1/ }).click();
  await expect(page.getByRole("heading", { name: "Шот 1" })).toBeVisible();

  // 3. Shot settings + two prompt revisions + readiness.
  await page.getByLabel("Кадры").fill("73");
  await page.getByLabel("FPS").fill("24");
  await page.getByRole("button", { name: "Сохранить" }).click();
  await expect(page.getByText("Параметры шота сохранены").first()).toBeVisible();
  await page.getByRole("button", { name: "Промпт", exact: true }).click();
  await page.locator("textarea").first().fill(PROMPT_V1);
  await page.getByRole("button", { name: "Новая версия промпта" }).click();
  await expect(page.getByText(/Создана версия промпта v1/).first()).toBeVisible();
  await page.locator("textarea").first().fill(PROMPT_V2);
  await page.getByRole("button", { name: "Новая версия промпта" }).click();
  await expect(page.getByText(/Создана версия промпта v2/).first()).toBeVisible();
  await expect(page.locator(".shot-actionbar").getByText("не готов")).toBeVisible();

  // 4. Render-ready via approved reference/composition/keyframe through API.
  const scenes = await apiJson(`/api/projects/${project.id}/scenes`);
  const scene = scenes.find((item: { title: string | null }) => item.title === "Stage5 Scene Edited");
  expect(scene).toBeTruthy();
  const shot = scene.shots.find((item: { sequence_no: number }) => item.sequence_no === 1);
  expect(shot).toBeTruthy();

  const reference = readFileSync(`${FIXTURES}/reference.png`);
  const referenceResponse = await request.post(
    `${API}/api/projects/${project.id}/references?kind=character_reference&character_id=${character.id}`,
    {
      headers: { "X-Mary-Token": TOKEN, "Content-Type": "image/png" },
      data: reference,
    },
  );
  expect(referenceResponse.ok()).toBeTruthy();
  const referenceAsset = await referenceResponse.json();
  await apiJson(`/api/reference-assets/${referenceAsset.id}/approve`, { method: "POST" });
  const composition = await apiJson(`/api/shots/${shot.id}/compositions`, {
    method: "POST",
    data: JSON.stringify({
      width: 64,
      height: 64,
      layers: [{ reference_asset_id: referenceAsset.id, z_index: 0 }],
    }),
  });
  await apiJson(`/api/shots/${shot.id}/compositions/${composition.revision}/render`, {
    method: "POST",
  });
  await apiJson(`/api/shots/${shot.id}/compositions/${composition.revision}/approve`, {
    method: "POST",
  });
  const keyframe = await apiJson(`/api/shots/${shot.id}/keyframe`, {
    method: "POST",
    data: "{}",
  });
  await apiJson(`/api/shots/${shot.id}/attempts/${keyframe.attempt_id}/promote-keyframe`, {
    method: "POST",
  });

  await page.reload();
  await expect(page.locator(".shot-actionbar").getByText("render-ready")).toBeVisible();
  await expect(page.getByRole("button", { name: "Запустить рендер" })).toBeEnabled();
  await page.getByRole("button", { name: "Рендер", exact: true }).click();

  // 5. Invalid seed error, then queue + mock worker + approve.
  await page.getByLabel("Seed (необязательно)").fill("-1");
  await page.getByRole("button", { name: "Запустить рендер" }).click();
  await expect(page.getByRole("alert")).toContainText("Seed");
  await page.getByLabel("Seed (необязательно)").fill("");

  const renderResponse = page.waitForResponse(
    (response) => response.url().includes(`/api/shots/${shot.id}/render`) && response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "Запустить рендер" }).click();
  const queued = await renderResponse;
  expect(queued.status()).toBe(202);
  await expect(page.getByRole("heading", { name: "Рендер", exact: true })).toBeVisible();
  await completeMockRender(shot.id);
  await page.reload();
  await page.getByRole("button", { name: "Дубли", exact: true }).click();
  const videoAttempt = page.locator("li.list__item--attempt").filter({ has: page.locator("video") }).first();
  await videoAttempt.getByRole("button", { name: "Утвердить" }).click();
  await expect(videoAttempt.getByText("утверждённый дубль")).toBeVisible();

  // 6. Export 30 and 24 FPS in browser.
  await page.goto("/#/exports");
  await expect(page.getByRole("heading", { name: "FPS и клипы" })).toBeVisible();
  await page.getByLabel("FPS").selectOption("30");
  await page.getByRole("button", { name: "Собрать MP4" }).click();
  await expect(page.getByText("Готовый ролик")).toBeVisible({ timeout: 60_000 });
  await expect(page.getByText(/30 fps/)).toBeVisible();
  await page.getByLabel("FPS").selectOption("24");
  await page.getByRole("button", { name: "Собрать MP4" }).click();
  await expect(page.getByText(/24 fps/)).toBeVisible({ timeout: 60_000 });

  // 7. Cancel/retry in JobProgress, then jobs page polling stability.
  await page.goto(`/#/shots/${shot.id}`);
  await expect(page.locator(".shot-actionbar").getByText("render-ready")).toBeVisible();
  await page.getByRole("button", { name: "Запустить рендер" }).click();
  await expect(page.getByRole("button", { name: "Отменить job" })).toBeVisible();
  await page.getByRole("button", { name: "Отменить job" }).click();
  await expect(page.getByText("Отменён").first()).toBeVisible();
  await expect(page.getByRole("button", { name: "Повторить job" })).toBeVisible();
  await page.getByRole("button", { name: "Повторить job" }).click();
  await expect(page.getByText("Ждёт повтора").first()).toBeVisible();
  await page.getByRole("button", { name: "Отменить job" }).click();
  await expect(page.getByText("Отменён").first()).toBeVisible();
  expect(dialogs.length).toBeGreaterThan(0);

  await page.goto("/#/jobs");
  await expect(page.getByRole("heading", { name: "Очередь и история" })).toBeVisible();
  await expect(page.getByText("Загрузка job")).toHaveCount(0);
  await page.waitForTimeout(5_500);
  await expect(page.getByText("Загрузка job")).toHaveCount(0);

  // 8. Reject a second completed video attempt only on test artifact.
  await page.goto(`/#/shots/${shot.id}`);
  await completeMockRenderViaUi(page, shot.id, request, WORKER, FIXTURES);
  await page.goto(`/#/shots/${shot.id}`);
  await page.getByRole("button", { name: "Дубли", exact: true }).click();
  const videoAttempts = page.locator("li.list__item--attempt").filter({ has: page.locator("video") });
  await expect(videoAttempts).toHaveCount(2);
  await videoAttempts.last().getByRole("button", { name: "Отклонить" }).click();
  await expect(page.getByText("Требует изменений").first()).toBeVisible();
});

async function completeMockRenderViaUi(
  page: import("@playwright/test").Page,
  shotId: string,
  request: import("@playwright/test").APIRequestContext,
  worker: string,
  fixtures: string,
): Promise<void> {
  await page.getByRole("button", { name: "Запустить рендер" }).click();
  const claim = await request.post(`${process.env.MARY_E2E_API_URL || "http://127.0.0.1:8001"}/api/worker/claim`, {
    headers: { "X-Worker-Token": worker, "Content-Type": "application/json" },
    data: JSON.stringify({ worker_name: "stage5-mock", lease_seconds: 60 }),
  });
  const job = await claim.json();
  const clip = readFileSync(`${fixtures}/clip.mp4`);
  const digest = createHash("sha256").update(clip).digest("hex");
  await request.post(
    `${process.env.MARY_E2E_API_URL || "http://127.0.0.1:8001"}/api/worker/jobs/${job.job_id}/artifacts?worker_name=stage5-mock&kind=video`,
    {
      headers: {
        "X-Worker-Token": worker,
        "Content-Type": "video/mp4",
        "X-Content-SHA256": digest,
      },
      data: clip,
    },
  );
  await request.post(
    `${process.env.MARY_E2E_API_URL || "http://127.0.0.1:8001"}/api/worker/jobs/${job.job_id}/complete`,
    {
      headers: { "X-Worker-Token": worker, "Content-Type": "application/json" },
      data: JSON.stringify({
        worker_name: "stage5-mock",
        duration_s: 1.0,
        native_fps: 24,
        parameters: { width: 64, height: 64 },
      }),
    },
  );
  await page.waitForTimeout(500);
}
