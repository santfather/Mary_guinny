import { useEffect, useState } from "react";

import { api } from "../api/client";
import type { RenderAgentStatus } from "../api/types";

export function useRenderAgent() {
  const [data, setData] = useState<RenderAgentStatus | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    async function load() {
      if (document.hidden) return;
      try {
        const next = await api.renderAgentStatus();
        if (alive) { setData(next); setError(null); }
      } catch (failure) {
        if (alive) setError(failure instanceof Error ? failure.message : "render agent offline");
      }
    }
    void load();
    const timer = window.setInterval(() => { void load(); }, 5000);
    const onVisibility = () => { if (!document.hidden) void load(); };
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      alive = false;
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, []);

  return { data, error };
}
