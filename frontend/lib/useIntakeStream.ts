"use client";

import { useState, useCallback, useRef } from "react";
import type { IntakeOutput } from "./api";

const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";

export type IntakeStreamEvent =
  | { type: "connected" }
  | { type: "started"; stage_run_id: string; message: string }
  | { type: "llm_started"; message: string }
  | {
      type: "llm_complete";
      provider: string;
      model: string;
      latency_ms: number;
      tokens_in?: number;
      tokens_out?: number;
      cost_eur?: number;
    }
  | {
      type: "awaiting_approval";
      intake_result: IntakeOutput;
      stage_run_id: string;
      message: string;
      clarification_round?: number;
    }
  | {
      type: "complete";
      intake_result: IntakeOutput;
      clarification_round?: number;
    }
  | { type: "error"; message: string };

interface UseIntakeStreamResult {
  isStreaming: boolean;
  events: IntakeStreamEvent[];
  intakeResult: IntakeOutput | null;
  status: string | null;
  clarificationRound: number | null;
  startStream: (ideaId: string, feedback?: string) => void;
  reset: () => void;
}

export function useIntakeStream(): UseIntakeStreamResult {
  const [isStreaming, setIsStreaming]   = useState(false);
  const [events, setEvents]             = useState<IntakeStreamEvent[]>([]);
  const [intakeResult, setIntakeResult] = useState<IntakeOutput | null>(null);
  const [status, setStatus]             = useState<string | null>(null);
  const [clarificationRound, setClarificationRound] = useState<number | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  const reset = useCallback(() => {
    abortRef.current?.abort();
    setIsStreaming(false);
    setEvents([]);
    setIntakeResult(null);
    setStatus(null);
    setClarificationRound(null);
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
        `${API_BASE}/ideas/${ideaId}/intake-stream?${qs.toString()}`,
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
        const parts = buffer.split("\n\n");
        buffer = parts.pop() ?? "";

        for (const part of parts) {
          const line = part.trim();
          if (!line.startsWith("data: ")) continue;
          try {
            const event: IntakeStreamEvent = JSON.parse(line.slice(6));
            setEvents((prev) => [...prev, event]);
            if (event.type === "awaiting_approval" || event.type === "complete") {
              setIntakeResult(event.intake_result);
              setStatus(event.type === "awaiting_approval" ? "awaiting_approval" : "completed");
              if (typeof event.clarification_round === "number") {
                setClarificationRound(event.clarification_round);
              }
            }
            if (event.type === "error") setStatus("error");
          } catch {
            // ignore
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

  return {
    isStreaming,
    events,
    intakeResult,
    status,
    clarificationRound,
    startStream,
    reset,
  };
}
