import { useState } from "react";

import { api } from "../api/client";
import { errorMessage } from "../errorMessage";
import type { PoseCheckResult } from "../motion";
import { poseLines } from "../motion";
import { Button } from "../ui/Button";

/** DECISIONS §4.39: сверка готового видео с черновиком. Подсказка, а не решение. */
export function PoseCheck({ shotId, attemptId }: { shotId: string; attemptId: string }) {
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<PoseCheckResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function check(): Promise<void> {
    setBusy(true);
    setError(null);
    try {
      setResult(await api.poseCheck(shotId, attemptId));
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="pose-check">
      <Button type="button" variant="secondary" size="sm" loading={busy} disabled={busy} onClick={() => void check()}>
        Сверить движение
      </Button>
      {result !== null && (
        <div role="status">
          <p className={result.status === "differs" || result.status === "not_seen" ? "warn" : "muted"}>{result.message}</p>
          {poseLines(result).map((line) => <p key={line} className="muted">{line}</p>)}
        </div>
      )}
      {error !== null && <p className="alert" role="alert">{error}</p>}
    </div>
  );
}
