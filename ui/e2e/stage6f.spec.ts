import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";

import { expect, test } from "@playwright/test";

const API = process.env.MARY_E2E_API_URL || "http://127.0.0.1:8001";
const TOKEN = process.env.MARY_E2E_TOKEN || "stage5-api-token-0123456789";
const WORKER = process.env.MARY_E2E_WORKER_TOKEN || "stage5-worker-token-0123456789";
const FIXTURES = process.env.MARY_E2E_FIXTURES || "/tmp/mary-stage5-fixtures";
const PROMPT = "stage6f quick generation prompt";

test("Stage 6F Quick Generate: upload, queue, mock worker, preview, repeat, cancel/retry", async ({
  page,
  request,
}) => {
  test.setTimeout(180_000);
  page.on("dialog", async (dialog) => dialog.accept());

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
      throw new Error(`${path}: ${response.status()} ${await response.text()}`);
    }
    return response.json();
  }

  async function workerClaim() {
    const response = await request.post(`${API}/api/worker/claim`, {
      headers: { "X-Worker-Token": WORKER, "Content-Type": "application/json" },
      data: JSON.stringify({ worker_name: "stage6f-mock", lease_seconds: 60 }),
    });
    expect(response.ok()).toBeTruthy();
    const job = await response.json();
    expect(job).not.toBeNull();
    return job as { job_id: string };
  }

  async function uploadAndComplete(jobId: string) {
    const clip = readFileSync(`${FIXTURES}/clip.mp4`);
    const digest = createHash("sha256").update(clip).digest("hex");
    const upload = await request.post(
      `${API}/api/worker/jobs/${jobId}/artifacts?worker_name=stage6f-mock&kind=video`,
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
    const complete = await request.post(`${API}/api/worker/jobs/${jobId}/complete`, {
      headers: { "X-Worker-Token": WORKER, "Content-Type": "application/json" },
      data: JSON.stringify({
        worker_name: "stage6f-mock",
        duration_s: 1.0,
        native_fps: 24,
        parameters: { width: 576, height: 1024 },
      }),
    });
    expect(complete.ok()).toBeTruthy();
  }

  await page.goto("/#/quick");
  await expect(page.getByRole("heading", { name: "Быстрая генерация" })).toBeVisible();
  await expect(page.getByText(/Разовый image-to-video/)).toBeVisible();
  await page.locator('input[type="file"]').setInputFiles(`${FIXTURES}/reference.png`);
  await expect(page.getByAltText("Входное изображение Quick Generate")).toBeVisible();
  await page.getByLabel("Prompt").fill(PROMPT);
  await page.getByLabel("Seed").selectOption("fixed");
  await page.getByLabel("Значение seed").fill("123");
  await page.getByLabel("Кадры (8k+1)").fill("73");
  await page.getByLabel("FPS").fill("24");
  await page.getByRole("button", { name: "Поставить в очередь" }).click();

  await expect(page.getByRole("heading", { name: "Рендер" })).toBeVisible();
  const history = await apiJson("/api/quick-generations?limit=5");
  const created = history.find((item: { prompt: string }) => item.prompt === PROMPT);
  expect(created).toBeTruthy();
  expect(created.seed).toBe(123);
  expect(created.frames).toBe(73);
  const job = await workerClaim();
  await uploadAndComplete(job.job_id);
  await page.waitForTimeout(500);
  await expect(page.getByRole("heading", { name: "Результат" })).toBeVisible({ timeout: 20_000 });
  await expect(page.getByRole("link", { name: "Скачать MP4" })).toBeVisible();
  const completed = (await apiJson("/api/quick-generations?limit=5")).find(
    (item: { prompt: string }) => item.prompt === PROMPT,
  );
  expect(completed.status).toBe("completed");
  expect(completed.output_artifact_id).toBeTruthy();
  expect(completed.input_artifact_id).toBeTruthy();

  // Repeat with the same parameters.
  await page.getByRole("button", { name: "Повторить" }).first().click();
  await expect(page.getByLabel("Prompt")).toHaveValue(PROMPT);
  await expect(page.getByLabel("Значение seed")).toHaveValue("123");

  // Cancel/retry a second quick job.
  await page.getByRole("button", { name: "Поставить в очередь" }).click();
  await expect(page.getByRole("button", { name: "Отменить job" })).toBeVisible();
  await page.getByRole("button", { name: "Отменить job" }).click();
  await expect(page.getByText("Отменён").first()).toBeVisible();
  await page.getByRole("button", { name: "Повторить job" }).click();
  await expect(page.getByText("Ждёт повтора").first()).toBeVisible();
  await page.getByRole("button", { name: "Отменить job" }).click();
  await expect(page.getByText("Отменён").first()).toBeVisible();

  // History remains available without a project.
  await page.reload();
  await expect(page.getByRole("heading", { name: "История Quick Generate" })).toBeVisible();
  await expect(page.getByText(PROMPT).first()).toBeVisible();
});
