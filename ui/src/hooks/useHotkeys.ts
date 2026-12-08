import { useEffect, useRef } from "react";

const EDITABLE = "input, textarea, select, [contenteditable='true']";

/** Global single-key shortcuts that never steal typing from form controls. */
export function useHotkeys(handlers: Record<string, () => void>, enabled = true): void {
  const latest = useRef(handlers);
  latest.current = handlers;

  useEffect(() => {
    if (!enabled) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      const target = event.target as HTMLElement | null;
      if (target !== null && (target.matches(EDITABLE) || target.closest(EDITABLE) !== null)) return;
      const key = event.key.length === 1 ? event.key.toLowerCase() : event.key;
      if (key === " " && target !== null && target.closest("button, a, [role='button']") !== null) return;
      const action = latest.current[key];
      if (action === undefined) return;
      event.preventDefault();
      action();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [enabled]);
}
