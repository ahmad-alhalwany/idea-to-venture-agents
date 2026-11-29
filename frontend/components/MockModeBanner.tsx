"use client";

import { useEffect, useState } from "react";

const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";

/**
 * Clear ops signal when the API is running with LLM_MODE=mock
 * so reviewers never mistake mock output for a live provider.
 */
export function MockModeBanner() {
  const [mock, setMock] = useState(false);

  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      try {
        const res = await fetch(`${API_BASE}/config`, { cache: "no-store" });
        if (!res.ok) return;
        const data = (await res.json()) as { llm_mode?: string };
        if (!cancelled) setMock((data.llm_mode || "").toLowerCase() === "mock");
      } catch {
        // API down — login page already shows Failed to fetch
      }
    };
    void load();
    const id = window.setInterval(load, 30_000);
    return () => {
      cancelled = true;
      window.clearInterval(id);
    };
  }, []);

  if (!mock) return null;

  return (
    <div
      role="status"
      className="sticky top-0 z-50 w-full bg-amber-500 text-amber-950 text-center text-xs font-bold tracking-wide py-1.5 border-b border-amber-600"
    >
      MOCK MODE — LLM responses are synthetic (LLM_MODE=mock)
    </div>
  );
}
