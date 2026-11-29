"use client";

import { useState, useCallback, useRef } from "react";
import type { MarketOutput } from "./api";

const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";

export type MarketStreamEvent =
  | { type: "connected" }
  | { type: "started"; stage_run_id: string; message: string }
  | { type: "llm_started"; message: string }
  | { type: "llm_complete"; provider: string; model: string; latency_ms: number }
  | { type: "awaiting_approval"; market_analysis: MarketOutput; stage_run_id: string; message: string }
  | { type: "complete"; market_analysis: MarketOutput }
  | { type: "error"; message: string };

interface UseMarketStreamResult {
  isStreaming: boolean;
  events: MarketStreamEvent[];
  marketAnalysis: MarketOutput | null;
  status: string | null;
  stageRunId: string | null;
  /** feedback اختياري: يُمرَّر بعد edit → re-run */
  startStream: (ideaId: string, feedback?: string) => void;
  reset: () => void;
}

/**
 * نفس بنية useEvaluationStream بالضبط.
 * الفرق: يستهلك /market-stream ويحفظ market_analysis بدلاً من evaluation.
 */
export function useMarketStream(): UseMarketStreamResult {
  const [isStreaming, setIsStreaming]       = useState(false);
  const [events, setEvents]                = useState<MarketStreamEvent[]>([]);
  const [marketAnalysis, setMarketAnalysis] = useState<MarketOutput | null>(null);
  const [status, setStatus]                = useState<string | null>(null);
  const [stageRunId, setStageRunId]        = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  const reset = useCallback(() => {
    abortRef.current?.abort();
    setIsStreaming(false);
    setEvents([]);
    setMarketAnalysis(null);
    setStatus(null);
    setStageRunId(null);
  }, []);

  const startStream = useCallback(async (ideaId: string, feedback?: string) => {
    const token = localStorage.getItem("access_token");
    if (!token) return;

    reset();
    setIsStreaming(true);
    abortRef.current = new AbortController();

    try {
      const qs = new URLSearchParams({ token });
      if (feedback?.trim()) qs.set("feedback", feedback.trim());

      const res = await fetch(
        `${API_BASE}/ideas/${ideaId}/market-stream?${qs.toString()}`,
        { signal: abortRef.current.signal }
      );

      if (!res.ok || !res.body) {
        const err = await res.json().catch(() => ({}));
        setEvents((e) => [...e, { type: "error", message: err.detail ?? "Stream failed" }]);
        return;
      }

      const reader  = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer    = "";

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });

        // SSE format: each event is "data: {...}\n\n"
        const parts = buffer.split("\n\n");
        buffer = parts.pop() ?? "";  // keep incomplete chunk

        for (const part of parts) {
          const line = part.trim();
          if (!line.startsWith("data: ")) continue;
          try {
            const event: MarketStreamEvent = JSON.parse(line.slice(6));
            setEvents((prev) => [...prev, event]);

            if (event.type === "awaiting_approval" || event.type === "complete") {
              setMarketAnalysis(event.market_analysis);
              setStatus(event.type === "awaiting_approval" ? "awaiting_approval" : "completed");
              if (event.type === "awaiting_approval") {
                setStageRunId(event.stage_run_id);
              }
            }
            if (event.type === "error") {
              setStatus("error");
            }
          } catch {
            // ignore malformed JSON
          }
        }
      }
    } catch (err: unknown) {
      if (err instanceof Error && err.name !== "AbortError") {
        setEvents((e) => [...e, { type: "error", message: err.message }]);
        setStatus("error");
      }
    } finally {
      setIsStreaming(false);
    }
  }, [reset]);

  return { isStreaming, events, marketAnalysis, status, stageRunId, startStream, reset };
}
