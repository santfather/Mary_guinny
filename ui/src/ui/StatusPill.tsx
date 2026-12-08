import { statusLabel } from "../labels";
import { Icon } from "./icons";

function tone(status: string): "ok" | "info" | "warn" | "danger" | "muted" {
  if (["approved", "completed", "active"].includes(status)) return "ok";
  if (["running", "leased", "pending", "prompt_ready"].includes(status)) return "info";
  if (["changes_requested", "retry_wait", "paused", "cancel_requested"].includes(status)) return "warn";
  if (["rejected", "failed", "lease_expired", "cancelled"].includes(status)) return "danger";
  return "muted";
}

export function StatusPill({ status, label }: { status: string; label?: string }) {
  const kind = tone(status);
  return (
    <span className={`ms-status ms-status--${kind}`}>
      {status === "running" && <span className="ms-status__pulse" aria-hidden="true" />}
      {kind === "ok" && <Icon name="check" size={12} />}
      {kind === "danger" && <Icon name="alert" size={12} />}
      {label ?? statusLabel(status)}
    </span>
  );
}
