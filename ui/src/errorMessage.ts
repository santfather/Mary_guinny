/** Одна политика отображения ошибок для UI: Error → message, иначе String. */
export function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}
