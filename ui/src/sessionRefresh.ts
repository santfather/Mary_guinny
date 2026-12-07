/**
 * Когда обновлять cookie-сессию для media-запросов (аудит 2026-12-07, п.6).
 *
 * Cookie живёт `expires_in` секунд (12 ч по умолчанию). Раньше UI запрашивал
 * её один раз при загрузке, и в долго открытой вкладке превью картинок и видео
 * через 12 ч начинали получать 401. Обновляем на 80 % срока, но не чаще раза
 * в минуту; без валидного срока — через час.
 */
export function sessionRefreshDelayMs(expiresInS: unknown): number {
  const fallback = 60 * 60 * 1000;
  if (typeof expiresInS !== "number" || !Number.isFinite(expiresInS) || expiresInS <= 0) {
    return fallback;
  }
  return Math.max(60 * 1000, Math.floor(expiresInS * 0.8 * 1000));
}

/** Пора ли обновить сессию: срок не задан или уже наступил. */
export function sessionRefreshDue(refreshAtMs: number, nowMs: number): boolean {
  return refreshAtMs <= 0 || nowMs >= refreshAtMs;
}
