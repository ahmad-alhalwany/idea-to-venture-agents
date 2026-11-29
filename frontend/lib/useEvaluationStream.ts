"use client";

import { useState, useCallback, useRef } from "react";
import type { EvaluationOutput, RunResponse } from "./api";

const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";

export type StreamEvent =
  | { type: "connected" }
  | { type: "started"; stage_run_id: string; message: string }
  | { type: "llm_started"; message: string }
  | { type: "llm_complete"; provider: string; model: string; latency_ms: number }
  | { type: "awaiting_approval"; evaluation: EvaluationOutput; stage_run_id: string; message: string }
  | { type: "complete"; evaluation: EvaluationOutput }
  | { type: "error"; message: string };

interface UseEvaluationStreamResult {
  isStreaming: boolean;
  events: StreamEvent[];
  evaluation: EvaluationOutput | null;
  status: string | null;
  stageRunId: string | null;
  /** feedback اختياري: يُمرَّر بعد edit → re-run */
  startStream: (ideaId: string, feedback?: string) => void;
  reset: () => void;
}

/**
 * Custom hook لاستهلاك SSE stream من الـ backend.
 *
 * لماذا fetch بدلاً من EventSource؟
 *   EventSource لا يدعم custom headers.
 *   نمرر JWT كـ query param عبر fetch مع ReadableStream.
 */
export function useEvaluationStream(): UseEvaluationStreamResult {
  const [isStreaming, setIsStreaming] = useState(false);
  const [events, setEvents] = useState<StreamEvent[]>([]);
  const [evaluation, setEvaluation] = useState<EvaluationOutput | null>(null);
  const [status, setStatus] = useState<string | null>(null);
  const [stageRunId, setStageRunId] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  const reset = useCallback(() => {
    abortRef.current?.abort();
    setIsStreaming(false);
    setEvents([]);
    setEvaluation(null);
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
        `${API_BASE}/ideas/${ideaId}/evaluate-stream?${qs.toString()}`,
        { signal: abortRef.current.signal }
      );

      if (!res.ok || !res.body) {
        const err = await res.json().catch(() => ({}));
        setEvents((e) => [...e, { type: "error", message: err.detail ?? "Stream failed" }]);
        return;
      }

      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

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
            const event: StreamEvent = JSON.parse(line.slice(6));
            setEvents((prev) => [...prev, event]);

            if (event.type === "awaiting_approval" || event.type === "complete") {
              setEvaluation(event.evaluation);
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

  return { isStreaming, events, evaluation, status, stageRunId, startStream, reset };
}
