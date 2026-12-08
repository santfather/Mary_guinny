/** STAGE 2: чистые правила статусов job для polling/abort (без DOM). */

export const ACTIVE_JOB_STATUSES = new Set([
  "pending",
  "leased",
  "running",
  "retry_wait",
  "cancel_requested",
]);

export const TERMINAL_JOB_STATUSES = new Set([
  "completed",
  "failed",
  "cancelled",
  "lease_expired",
]);

export function isActiveJob(status: string): boolean {
  return ACTIVE_JOB_STATUSES.has(status);
}

export function isTerminalJob(status: string): boolean {
  return TERMINAL_JOB_STATUSES.has(status);
}

/** lease_expired — не «вечный running»: polling останавливается, нужен retry. */
export function isRecoveryRequired(status: string): boolean {
  return status === "lease_expired" || status === "cancel_requested";
}

export function canCancelJob(status: string): boolean {
  return ["pending", "retry_wait", "leased", "running"].includes(status);
}

export function canRetryJob(
  status: string,
  attempts: number,
  maxAttempts: number,
): boolean {
  return (
    ["failed", "cancelled", "lease_expired"].includes(status) &&
    attempts < maxAttempts
  );
}

export function jobStatusHint(status: string): string | null {
  if (status === "cancel_requested") {
    return "Отмена запрошена: ComfyUI prompt не прерывается, дождитесь завершения.";
  }
  if (status === "lease_expired") {
    return "Воркер пропал: задача вернётся в очередь автоматически? Проверьте lease и retry.";
  }
  if (status === "retry_wait") {
    return "Ожидает повтора после ошибки.";
  }
  return null;
}
