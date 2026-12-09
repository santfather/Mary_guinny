import { StatusPill } from "../ui/StatusPill";

/** Compatibility wrapper; all new code should use StatusPill directly. */
export function StatusBadge({ status }: { status: string }) {
  return <StatusPill status={status} />;
}
