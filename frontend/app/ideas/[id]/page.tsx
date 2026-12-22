"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  getIdea, getIdeaCosts, getIdeaPipeline, getIdeaApprovals, submitDecision, submitMarketDecision, submitBusinessDecision, submitCriticDecision,
  submitIntakeDecision, submitIntakeClarifications, MAX_CLARIFICATION_ROUNDS,
  SEND_BACK_TARGETS,
  type EvaluationOutput, type MarketOutput, type BusinessCaseOutput, type CriticOutput, type RunResponse,
  type IdeaCostResponse, type IntakeOutput, type ApprovalHistoryItem, type CriticDecision, type SendBackTarget,
  getUnderTheHood, verifyAuditLog, getEvidence, reportGuardrailFalsePositive, getDemoStatus
} from "@/lib/api";
import { useAuth } from "@/contexts/AuthContext";
import { AppHeader } from "@/components/AppHeader";
import { STAGE_META } from "@/lib/utils";
import { useEvaluationStream } from "@/lib/useEvaluationStream";
import { useMarketStream } from "@/lib/useMarketStream";
import { useBusinessStream } from "@/lib/useBusinessStream";
import { useCriticStream } from "@/lib/useCriticStream";
import { useIntakeStream } from "@/lib/useIntakeStream";
import Link from "next/link";
import { useParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import {
  ArrowLeft, Bot, CheckCircle, XCircle, Loader2,
  Star, TrendingUp, AlertTriangle, ChevronRight, Zap, Cpu, Clock,
  BarChart2, Shield, Lightbulb, Briefcase, Wallet, Search, Activity, ClipboardList
} from "lucide-react";

// ── Stage Progress Bar ───────────────────────────────────────

const STAGES = ["intake", "evaluation", "market_analysis", "business_case", "critic", "venture_ready"];

function StageFailureBanner({
  error,
  onRetry,
  busy,
}: {
  error: string;
  onRetry: () => void;
  busy: boolean;
}) {
  const lines = error.split("\n").map((l) => l.trim()).filter(Boolean);
  return (
    <div className="bg-red-50 border border-red-200 rounded-2xl p-6 text-center space-y-3">
      <XCircle className="w-10 h-10 text-red-400 mx-auto" />
      <p className="text-sm font-medium text-red-800">Stage failed</p>
      <div className="text-xs text-red-700 text-left max-w-xl mx-auto space-y-1">
        {lines.map((line, i) => (
          <p key={i} className={line.startsWith("•") ? "pl-1" : "font-medium"}>
            {line}
          </p>
        ))}
      </div>
      <p className="text-[10px] text-red-400">Full provider details are in server logs / llm_calls.</p>
      <button
        onClick={onRetry}
        disabled={busy}
        className="inline-flex items-center gap-2 px-6 py-2.5 bg-red-600 text-white text-sm font-medium rounded-lg hover:bg-red-700 disabled:opacity-50"
      >
        {busy ? <Loader2 className="w-4 h-4 animate-spin" /> : <Zap className="w-4 h-4" />}
        Retry stage
      </button>
    </div>
  );
}

function StageProgress({
  current,
  checkpoints,
  activeStreamStage,
}: {
  current: string;
  checkpoints?: Record<string, "allow" | "block" | "pending">;
  activeStreamStage?: string | null;
}) {
  const idx = STAGES.indexOf(current);
  const cpEntries: Array<{ key: string; label: string }> = [
    { key: "user_input", label: "user_input" },
    { key: "web_snippet", label: "web_snippet" },
    { key: "reviewer_comment", label: "reviewer_comment" },
  ];
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-1.5">
        {STAGES.map((stage, i) => {
          const meta = STAGE_META[stage];
          const isActive = stage === current;
          const isStreaming = stage === activeStreamStage;
          const isDone = i < idx;
          return (
            <div key={stage} className="flex items-center gap-1">
              <div className={`flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium transition-all
                ${isStreaming ? "bg-indigo-600 text-white shadow-sm ring-2 ring-indigo-200" :
                  isActive ? "bg-blue-600 text-white shadow-sm" :
                  isDone ? "bg-green-100 text-green-700" : "bg-gray-100 text-gray-400"}`}>
                {isStreaming ? <Loader2 className="w-3 h-3 animate-spin" /> : isDone ? <CheckCircle className="w-3 h-3" /> : null}
                {meta.label}
              </div>
              {i < STAGES.length - 1 && (
                <ChevronRight className="w-3 h-3 text-gray-300 flex-shrink-0 hidden sm:inline" />
              )}
            </div>
          );
        })}
      </div>
      {checkpoints && (
        <div className="flex flex-wrap items-center gap-2 pt-1 text-[11px]">
          <span className="text-gray-400 font-medium uppercase tracking-wide">Guardrail checkpoints:</span>
          {cpEntries.map(({ key, label }) => {
            const state = checkpoints[key] ?? "pending";
            return (
              <span
                key={key}
                className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 font-mono border ${
                  state === "block"
                    ? "bg-red-50 text-red-700 border-red-200"
                    : state === "allow"
                      ? "bg-emerald-50 text-emerald-700 border-emerald-200"
                      : "bg-gray-50 text-gray-500 border-gray-200"
                }`}
              >
                {state === "block" ? "⛔" : state === "allow" ? "✓" : "·"} {label}
                <span className="font-sans text-[10px] opacity-80">
                  ({state === "block" ? "blocked" : state === "allow" ? "allowed" : "not run"})
                </span>
              </span>
            );
          })}
        </div>
      )}
    </div>
  );
}

// ── SSE Progress Feed ────────────────────────────────────────

type StreamEvent =
  | { type: "connected" }
  | { type: "started"; stage_run_id: string; message: string }
  | { type: "llm_started"; message: string }
  | { type: "llm_complete"; provider: string; model: string; latency_ms: number }
  | { type: "awaiting_approval"; evaluation: EvaluationOutput; stage_run_id: string; message: string }
  | { type: "complete"; evaluation: EvaluationOutput }
  | { type: "error"; message: string };

const EVENT_ICONS: Record<string, React.ReactNode> = {
  connected:         <Zap       className="w-3.5 h-3.5 text-blue-500"   />,
  started:           <Bot       className="w-3.5 h-3.5 text-purple-500" />,
  llm_started:       <Cpu       className="w-3.5 h-3.5 text-orange-400" />,
  llm_complete:      <Clock     className="w-3.5 h-3.5 text-green-500"  />,
  awaiting_approval: <CheckCircle className="w-3.5 h-3.5 text-green-600" />,
  error:             <XCircle   className="w-3.5 h-3.5 text-red-500"    />,
};

function EventFeed({ events }: { events: StreamEvent[] }) {
  if (events.length === 0) return null;
  return (
    <div className="bg-gray-900 rounded-xl p-4 font-mono text-xs space-y-1.5">
      {events.map((e, i) => (
        <div key={i} className="flex items-start gap-2">
          <span className="mt-0.5 flex-shrink-0">{EVENT_ICONS[e.type] ?? <Zap className="w-3.5 h-3.5" />}</span>
          <span className={`
            ${e.type === "error" ? "text-red-400" :
              e.type === "awaiting_approval" || e.type === "complete" ? "text-green-400" :
              "text-gray-300"}
          `}>
            {e.type === "llm_complete"
              ? `✓ LLM done  provider=${(e as Extract<StreamEvent, {type:"llm_complete"}>).provider}  ${(e as Extract<StreamEvent, {type:"llm_complete"}>).latency_ms}ms`
              : "message" in e
                ? (e as {message: string}).message
                : e.type}
          </span>
        </div>
      ))}
    </div>
  );
}

// ── Intake Panel ─────────────────────────────────────────────

function IntakePanel({
  intake,
  status,
  ideaId,
  canDecide,
  isOwner,
  clarificationRound,
  onEditRerun,
  onOwnerAnswersRerun,
}: {
  intake: IntakeOutput;
  status: string;
  ideaId: string;
  /** reviewer/admin AND not the idea owner (SoD) */
  canDecide: boolean;
  isOwner: boolean;
  clarificationRound: number;
  onEditRerun?: (feedback: string) => void;
  onOwnerAnswersRerun?: () => void;
}) {
  const qc = useQueryClient();
  const [comment, setComment] = useState("");
  const [runStatus, setRunStatus] = useState<RunResponse | null>(null);
  const [ownerAnswers, setOwnerAnswers] = useState<string[]>(
    () => intake.clarifying_questions.map(() => "")
  );

  const stillIncomplete = !!intake.still_incomplete;
  const canOwnerClarify =
    isOwner &&
    status === "awaiting_approval" &&
    intake.recommendation === "needs_clarification" &&
    !stillIncomplete &&
    clarificationRound < MAX_CLARIFICATION_ROUNDS &&
    intake.clarifying_questions.length > 0;

  const { mutate: decide, isPending } = useMutation({
    mutationFn: (decision: "approved" | "rejected" | "edited") =>
      submitIntakeDecision(ideaId, decision, comment),
    onSuccess: (res, decision) => {
      setRunStatus(res);
      qc.invalidateQueries({ queryKey: ["idea", ideaId] });
      qc.invalidateQueries({ queryKey: ["idea-costs", ideaId] });
      qc.invalidateQueries({ queryKey: ["idea-pipeline", ideaId] });
      qc.invalidateQueries({ queryKey: ["idea-approvals", ideaId] });
      if (decision === "edited" && comment.trim() && onEditRerun) {
        onEditRerun(comment.trim());
      }
    },
  });

  const { mutate: submitAnswers, isPending: answering } = useMutation({
    mutationFn: () => submitIntakeClarifications(ideaId, ownerAnswers),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["idea-pipeline", ideaId] });
      qc.invalidateQueries({ queryKey: ["idea-costs", ideaId] });
      onOwnerAnswersRerun?.();
    },
  });

  return (
    <div className="bg-white rounded-2xl border border-gray-100 p-6 shadow-sm space-y-5">
      <div className="flex items-center gap-2">
        <ClipboardList className="w-5 h-5 text-slate-600" />
        <h2 className="font-semibold text-gray-900">Intake Check</h2>
        <span className={`ml-auto text-xs font-medium px-2.5 py-1 rounded-full
          ${intake.recommendation === "ready" ? "bg-green-100 text-green-700" :
            stillIncomplete ? "bg-orange-100 text-orange-800" : "bg-amber-100 text-amber-800"}`}>
          {intake.recommendation === "ready" ? "Ready" :
            stillIncomplete ? "Still incomplete" : "Needs clarification"}
        </span>
      </div>

      <p className="text-sm text-gray-600 leading-relaxed">{intake.readiness_notes}</p>

      {stillIncomplete && (
        <p className="text-xs text-orange-800 bg-orange-50 border border-orange-100 rounded-lg px-3 py-2">
          Max {MAX_CLARIFICATION_ROUNDS} clarification rounds used — awaiting independent reviewer.
        </p>
      )}

      {intake.clarifying_questions.length > 0 && !canOwnerClarify && (
        <div>
          <p className="text-xs font-semibold text-gray-700 uppercase tracking-wide mb-2">Clarifying Questions</p>
          <ol className="list-decimal list-inside space-y-1">
            {intake.clarifying_questions.map((q, i) => (
              <li key={i} className="text-xs text-gray-600">{q}</li>
            ))}
          </ol>
        </div>
      )}

      {intake.missing_aspects.length > 0 && (
        <div>
          <p className="text-xs font-semibold text-gray-700 uppercase tracking-wide mb-2">Missing Aspects</p>
          <ul className="space-y-1">
            {intake.missing_aspects.map((m, i) => (
              <li key={i} className="text-xs text-gray-600 flex gap-1.5">
                <span className="text-amber-400 mt-0.5">•</span> {m}
              </li>
            ))}
          </ul>
        </div>
      )}

      {canOwnerClarify && !runStatus && (
        <div className="border-t border-gray-100 pt-5 space-y-3">
          <p className="text-sm font-medium text-gray-700">
            Answer clarifying questions (round {clarificationRound + 1}/{MAX_CLARIFICATION_ROUNDS}):
          </p>
          {intake.clarifying_questions.map((q, i) => (
            <div key={i} className="space-y-1">
              <label className="text-xs text-gray-600 font-medium">{i + 1}. {q}</label>
              <textarea
                value={ownerAnswers[i] ?? ""}
                onChange={(e) => {
                  const next = [...ownerAnswers];
                  next[i] = e.target.value;
                  setOwnerAnswers(next);
                }}
                rows={2}
                className="w-full px-3 py-2 border border-gray-200 rounded-lg text-sm text-gray-900 focus:outline-none focus:ring-2 focus:ring-slate-500 resize-none"
              />
            </div>
          ))}
          <button
            onClick={() => submitAnswers()}
            disabled={answering || !ownerAnswers.some((a) => a.trim())}
            className="w-full py-2.5 bg-amber-500 text-white text-sm font-medium rounded-lg hover:bg-amber-600 disabled:opacity-50 flex items-center justify-center gap-2"
          >
            {answering ? <Loader2 className="w-4 h-4 animate-spin" /> : <AlertTriangle className="w-4 h-4" />}
            Submit answers &amp; re-check
          </button>
        </div>
      )}

      {status === "awaiting_approval" && canDecide && !runStatus && (
        <div className="border-t border-gray-100 pt-5 space-y-3">
          <p className="text-sm font-medium text-gray-700">Your decision:</p>
          <textarea
            value={comment}
            onChange={(e) => setComment(e.target.value)}
            placeholder="Optional comment (Edit: reviewer notes for re-run)..."
            rows={3}
            className="w-full px-3 py-2 border border-gray-200 rounded-lg text-sm text-gray-900 focus:outline-none focus:ring-2 focus:ring-slate-500 resize-none"
          />
          <div className="flex flex-col sm:flex-row gap-3">
            <button
              onClick={() => decide("approved")}
              disabled={isPending}
              className="flex-1 py-2.5 bg-green-600 text-white text-sm font-medium rounded-lg hover:bg-green-700 disabled:opacity-50 flex items-center justify-center gap-2"
            >
              {isPending ? <Loader2 className="w-4 h-4 animate-spin" /> : <CheckCircle className="w-4 h-4" />}
              Approve → Evaluation
            </button>
            <button
              onClick={() => decide("edited")}
              disabled={isPending || !comment.trim()}
              className="flex-1 py-2.5 bg-amber-500 text-white text-sm font-medium rounded-lg hover:bg-amber-600 disabled:opacity-50 flex items-center justify-center gap-2"
            >
              {isPending ? <Loader2 className="w-4 h-4 animate-spin" /> : <AlertTriangle className="w-4 h-4" />}
              Edit &amp; re-run
            </button>
            <button
              onClick={() => decide("rejected")}
              disabled={isPending}
              className="flex-1 py-2.5 bg-red-600 text-white text-sm font-medium rounded-lg hover:bg-red-700 disabled:opacity-50 flex items-center justify-center gap-2"
            >
              {isPending ? <Loader2 className="w-4 h-4 animate-spin" /> : <XCircle className="w-4 h-4" />}
              Reject
            </button>
          </div>
        </div>
      )}
      {status === "awaiting_approval" && !canDecide && !canOwnerClarify && !runStatus && (
        <p className="text-xs text-gray-500 border-t border-gray-100 pt-4">
          Awaiting an independent reviewer (separation of duties — owners cannot decide on their own idea).
        </p>
      )}

      {runStatus && (
        <div className={`rounded-lg px-4 py-3 text-sm font-medium border
          ${runStatus.status === "approved" ? "bg-green-50 text-green-700 border-green-200" :
            runStatus.status === "edited" ? "bg-amber-50 text-amber-800 border-amber-200" :
            "bg-red-50 text-red-700 border-red-200"}`}>
          {runStatus.message}
        </div>
      )}
    </div>
  );
}


// ── Evaluation Panel ─────────────────────────────────────────

function EvaluationPanel({
  similarSearchEnabled = true,
  evaluation,
  status,
  ideaId,
  canDecide,
  onEditRerun,
}: {
  similarSearchEnabled?: boolean;
  evaluation: EvaluationOutput;
  status: string;
  ideaId: string;
  canDecide: boolean;
  /** يُستدعى بعد edit ناجح لإعادة تشغيل الـ stream مع الـ feedback */
  onEditRerun?: (feedback: string) => void;
}) {
  const qc = useQueryClient();
  const [comment, setComment] = useState("");
  const [runStatus, setRunStatus] = useState<RunResponse | null>(null);

  const { mutate: decide, isPending } = useMutation({
    mutationFn: (decision: "approved" | "rejected" | "edited") =>
      submitDecision(ideaId, decision, comment),
    onSuccess: (res, decision) => {
      setRunStatus(res);
      qc.invalidateQueries({ queryKey: ["idea", ideaId] });
      qc.invalidateQueries({ queryKey: ["idea-costs", ideaId] });
      qc.invalidateQueries({ queryKey: ["idea-pipeline", ideaId] });
      qc.invalidateQueries({ queryKey: ["idea-approvals", ideaId] });
      if (decision === "edited" && comment.trim() && onEditRerun) {
        onEditRerun(comment.trim());
      }
    },
  });

  const scoreColor =
    evaluation.score >= 7 ? "text-green-600" :
    evaluation.score >= 5 ? "text-yellow-600" :
    "text-red-600";

  return (
    <div className="bg-white rounded-2xl border border-gray-100 p-6 shadow-sm space-y-5">
      <div className="flex items-center gap-2">
        <Bot className="w-5 h-5 text-blue-600" />
        <h2 className="font-semibold text-gray-900">AI Evaluation</h2>
        <span className={`ml-auto text-2xl font-bold ${scoreColor}`}>
          {evaluation.score}<span className="text-sm font-normal text-gray-400">/10</span>
        </span>
      </div>

      <p className="text-sm text-gray-600 leading-relaxed">{evaluation.summary}</p>

      {(evaluation.feasibility || evaluation.innovation || evaluation.risk || evaluation.strategic_fit) && (
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          {(
            [
              ["Feasibility", evaluation.feasibility],
              ["Innovation", evaluation.innovation],
              ["Risk", evaluation.risk],
              ["Strategic fit", evaluation.strategic_fit],
            ] as const
          ).map(([label, crit]) =>
            crit ? (
              <div key={label} className="rounded-lg border border-gray-100 bg-gray-50 px-3 py-2">
                <div className="flex items-center justify-between gap-2 mb-1">
                  <span className="text-[10px] font-semibold uppercase tracking-wide text-gray-500">{label}</span>
                  <span className="text-sm font-bold text-gray-900">{crit.score}/10</span>
                </div>
                <p className="text-xs text-gray-600 leading-relaxed">{crit.reason}</p>
              </div>
            ) : null
          )}
        </div>
      )}

      {!similarSearchEnabled && (
        <p className="rounded-lg border border-gray-200 bg-gray-50 px-3 py-2 text-xs text-gray-600">
          Similar-idea search is disabled in the live demo.
        </p>
      )}

      {(evaluation.similar_ideas?.length ?? evaluation.similar_idea_ids?.length ?? 0) > 0 && (
        <div>
          <p className="text-xs font-semibold text-gray-700 uppercase tracking-wide mb-2">
            Similar ideas ({evaluation.similar_ideas?.length ?? evaluation.similar_idea_ids!.length})
          </p>
          <ul className="space-y-1">
            {(evaluation.similar_ideas && evaluation.similar_ideas.length > 0
              ? evaluation.similar_ideas
              : (evaluation.similar_idea_ids ?? []).map((id) => ({ id, title: id }))
            ).map((s) => (
              <li key={s.id} className="text-xs">
                <Link href={`/ideas/${s.id}`} className="text-blue-600 hover:underline font-medium">
                  {s.title}
                </Link>
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <div>
          <div className="flex items-center gap-1.5 mb-2">
            <TrendingUp className="w-4 h-4 text-green-500" />
            <span className="text-xs font-semibold text-gray-700 uppercase tracking-wide">Strengths</span>
          </div>
          <ul className="space-y-1">
            {evaluation.strengths.map((s, i) => (
              <li key={i} className="text-xs text-gray-600 flex gap-1.5">
                <span className="text-green-400 mt-0.5">•</span> {s}
              </li>
            ))}
          </ul>
        </div>
        <div>
          <div className="flex items-center gap-1.5 mb-2">
            <AlertTriangle className="w-4 h-4 text-orange-400" />
            <span className="text-xs font-semibold text-gray-700 uppercase tracking-wide">Weaknesses</span>
          </div>
          <ul className="space-y-1">
            {evaluation.weaknesses.map((w, i) => (
              <li key={i} className="text-xs text-gray-600 flex gap-1.5">
                <span className="text-orange-400 mt-0.5">•</span> {w}
              </li>
            ))}
          </ul>
        </div>
      </div>

      <div className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-sm font-medium
        ${evaluation.recommendation === "proceed" ? "bg-green-50 text-green-700" : "bg-red-50 text-red-700"}`}>
        {evaluation.recommendation === "proceed"
          ? <><CheckCircle className="w-4 h-4" /> Recommended: Proceed</>
          : <><XCircle className="w-4 h-4" /> Recommended: Reject</>}
      </div>

      {/* Reviewer decision UI */}
      {status === "awaiting_approval" && canDecide && !runStatus && (
        <div className="border-t border-gray-100 pt-5 space-y-3">
          <p className="text-sm font-medium text-gray-700">Your decision:</p>
          <textarea
            value={comment}
            onChange={(e) => setComment(e.target.value)}
            placeholder="Comment required for Edit; optional for Approve/Reject..."
            rows={2}
            className="w-full px-3 py-2 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 resize-none"
          />
          <div className="flex flex-col sm:flex-row gap-3">
            <button
              onClick={() => decide("approved")}
              disabled={isPending}
              className="flex-1 py-2.5 bg-green-600 text-white text-sm font-medium rounded-lg hover:bg-green-700 disabled:opacity-50 flex items-center justify-center gap-2"
            >
              {isPending ? <Loader2 className="w-4 h-4 animate-spin" /> : <CheckCircle className="w-4 h-4" />}
              Approve
            </button>
            <button
              onClick={() => decide("edited")}
              disabled={isPending || !comment.trim()}
              className="flex-1 py-2.5 bg-amber-500 text-white text-sm font-medium rounded-lg hover:bg-amber-600 disabled:opacity-50 flex items-center justify-center gap-2"
              title="Requires a comment — agent will re-run with your feedback"
            >
              {isPending ? <Loader2 className="w-4 h-4 animate-spin" /> : <AlertTriangle className="w-4 h-4" />}
              Request Edit
            </button>
            <button
              onClick={() => decide("rejected")}
              disabled={isPending}
              className="flex-1 py-2.5 bg-red-600 text-white text-sm font-medium rounded-lg hover:bg-red-700 disabled:opacity-50 flex items-center justify-center gap-2"
            >
              {isPending ? <Loader2 className="w-4 h-4 animate-spin" /> : <XCircle className="w-4 h-4" />}
              Reject
            </button>
          </div>
        </div>
      )}
      {status === "awaiting_approval" && !canDecide && !runStatus && (
        <p className="text-xs text-gray-500 border-t border-gray-100 pt-4">
          Awaiting an independent reviewer (separation of duties — owners cannot decide on their own idea).
        </p>
      )}

      {runStatus && (
        <div className={`rounded-lg px-4 py-3 text-sm font-medium border
          ${runStatus.status === "approved" ? "bg-green-50 text-green-700 border-green-200" :
            runStatus.status === "edited" ? "bg-amber-50 text-amber-800 border-amber-200" :
            "bg-red-50 text-red-700 border-red-200"}`}>
          {runStatus.message}
        </div>
      )}
    </div>
  );
}

// ── Market Analysis Panel ─────────────────────────────────────

const THREAT_COLOR: Record<string, string> = {
  low:    "bg-green-100 text-green-700",
  medium: "bg-yellow-100 text-yellow-700",
  high:   "bg-red-100 text-red-700",
};

const MARKET_RECO_STYLE: Record<string, string> = {
  invest:  "bg-green-50 text-green-700 border-green-200",
  monitor: "bg-yellow-50 text-yellow-700 border-yellow-200",
  avoid:   "bg-red-50 text-red-700 border-red-200",
};

function MarketAnalysisPanel({
  market,
  status,
  ideaId,
  canDecide,
  onEditRerun,
}: {
  market: MarketOutput;
  status: string;
  ideaId: string;
  canDecide: boolean;
  onEditRerun?: (feedback: string) => void;
}) {
  const qc = useQueryClient();
  const [comment, setComment] = useState("");
  const [runStatus, setRunStatus] = useState<RunResponse | null>(null);

  const { mutate: decide, isPending } = useMutation({
    mutationFn: (decision: "approved" | "rejected" | "edited") =>
      submitMarketDecision(ideaId, decision, comment),
    onSuccess: (res, decision) => {
      setRunStatus(res);
      qc.invalidateQueries({ queryKey: ["idea", ideaId] });
      qc.invalidateQueries({ queryKey: ["idea-costs", ideaId] });
      qc.invalidateQueries({ queryKey: ["idea-pipeline", ideaId] });
      qc.invalidateQueries({ queryKey: ["idea-approvals", ideaId] });
      if (decision === "edited" && comment.trim() && onEditRerun) {
        onEditRerun(comment.trim());
      }
    },
  });

  const scoreColor =
    market.opportunity_score >= 7 ? "text-green-600" :
    market.opportunity_score >= 5 ? "text-yellow-600" : "text-red-600";

  return (
    <div className="bg-white rounded-2xl border border-gray-100 p-6 shadow-sm space-y-5">
      {/* Header */}
      <div className="flex items-center gap-2">
        <BarChart2 className="w-5 h-5 text-indigo-600" />
        <h2 className="font-semibold text-gray-900">Market Analysis</h2>
        <span className={`ml-auto text-2xl font-bold ${scoreColor}`}>
          {market.opportunity_score}<span className="text-sm font-normal text-gray-400">/10</span>
        </span>
      </div>

      {/* Market Size */}
      {market.low_evidence && (
        <p className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
          Low evidence — the guardrail dropped most web snippets before they reached the analyst
          {typeof market.snippets_kept === "number" && typeof market.snippets_screened === "number"
            ? ` (${market.snippets_kept}/${market.snippets_screened} kept).`
            : "."}
        </p>
      )}

      <div className="bg-indigo-50 rounded-xl px-4 py-3">
        <p className="text-xs font-semibold text-indigo-500 uppercase tracking-wide mb-1">Market Size</p>
        <p className="text-sm font-medium text-indigo-900">{market.market_size}</p>
      </div>

      {/* Competitors */}
      {market.top_competitors.length > 0 && (
        <div>
          <div className="flex items-center gap-1.5 mb-3">
            <Shield className="w-4 h-4 text-gray-500" />
            <span className="text-xs font-semibold text-gray-700 uppercase tracking-wide">Top Competitors</span>
          </div>
          <div className="space-y-2">
            {market.top_competitors.map((c, i) => (
              <div key={i} className="flex items-start gap-3 bg-gray-50 rounded-lg px-3 py-2.5">
                <span className={`flex-shrink-0 text-xs font-medium px-2 py-0.5 rounded-full ${THREAT_COLOR[c.threat] ?? "bg-gray-100 text-gray-600"}`}>
                  {c.threat}
                </span>
                <div>
                  <p className="text-sm font-medium text-gray-800">{c.name}</p>
                  <p className="text-xs text-gray-500 mt-0.5">{c.description}</p>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Key Insights */}
      <div>
        <div className="flex items-center gap-1.5 mb-2">
          <Lightbulb className="w-4 h-4 text-yellow-500" />
          <span className="text-xs font-semibold text-gray-700 uppercase tracking-wide">Key Insights</span>
        </div>
        <ul className="space-y-1">
          {market.key_insights.map((insight, i) => (
            <li key={i} className="text-xs text-gray-600 flex gap-1.5">
              <span className="text-indigo-400 mt-0.5">•</span> {insight}
            </li>
          ))}
        </ul>
      </div>

      {(market.search_queries?.length ?? 0) > 0 && (
        <div>
          <p className="text-xs font-semibold text-gray-700 uppercase tracking-wide mb-2">
            Search queries
          </p>
          <ol className="list-decimal list-inside space-y-1">
            {market.search_queries!.map((q, i) => (
              <li key={i} className="text-xs text-gray-600 font-mono">{q}</li>
            ))}
          </ol>
        </div>
      )}

      {/* Live web sources / citations */}
      {market.sources && market.sources.length > 0 && (
        <div>
          <div className="flex items-center gap-1.5 mb-2">
            <Search className="w-4 h-4 text-indigo-500" />
            <span className="text-xs font-semibold text-gray-700 uppercase tracking-wide">
              Sources ({market.sources.length})
            </span>
          </div>
          <ol className="space-y-2 list-decimal list-inside">
            {market.sources.map((s, i) => (
              <li key={i} className="text-xs text-gray-600">
                <a
                  href={s.url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="text-indigo-600 hover:underline font-medium break-all"
                >
                  {s.title || s.url}
                </a>
                <span
                  className="ml-1.5 inline-flex items-center rounded bg-amber-50 px-1.5 py-0.5 text-[10px] font-medium text-amber-800 border border-amber-200"
                  title="URL came from an unverified web search snippet"
                >
                  unverified
                </span>
                {s.snippet && (
                  <p className="mt-0.5 text-gray-500 pl-4 line-clamp-2">{s.snippet}</p>
                )}
              </li>
            ))}
          </ol>
        </div>
      )}

      {/* Recommendation */}
      <div className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-sm font-medium border
        ${MARKET_RECO_STYLE[market.recommendation] ?? "bg-gray-50 text-gray-700 border-gray-200"}`}>
        {market.recommendation === "invest"  && <><CheckCircle className="w-4 h-4" /> Recommended: Invest</>}
        {market.recommendation === "monitor" && <><AlertTriangle className="w-4 h-4" /> Recommended: Monitor</>}
        {market.recommendation === "avoid"   && <><XCircle className="w-4 h-4" /> Recommended: Avoid</>}
      </div>

      {/* Reviewer decision UI */}
      {status === "awaiting_approval" && canDecide && !runStatus && (
        <div className="border-t border-gray-100 pt-5 space-y-3">
          <p className="text-sm font-medium text-gray-700">Your decision on market analysis:</p>
          <textarea
            value={comment}
            onChange={(e) => setComment(e.target.value)}
            placeholder="Comment required for Edit; optional for Approve/Reject..."
            rows={2}
            className="w-full px-3 py-2 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500 resize-none"
          />
          <div className="flex flex-col sm:flex-row gap-3">
            <button
              onClick={() => decide("approved")}
              disabled={isPending}
              className="flex-1 py-2.5 bg-green-600 text-white text-sm font-medium rounded-lg hover:bg-green-700 disabled:opacity-50 flex items-center justify-center gap-2"
            >
              {isPending ? <Loader2 className="w-4 h-4 animate-spin" /> : <CheckCircle className="w-4 h-4" />}
              Approve
            </button>
            <button
              onClick={() => decide("edited")}
              disabled={isPending || !comment.trim()}
              className="flex-1 py-2.5 bg-amber-500 text-white text-sm font-medium rounded-lg hover:bg-amber-600 disabled:opacity-50 flex items-center justify-center gap-2"
              title="Requires a comment — agent will re-run with your feedback"
            >
              {isPending ? <Loader2 className="w-4 h-4 animate-spin" /> : <AlertTriangle className="w-4 h-4" />}
              Request Edit
            </button>
            <button
              onClick={() => decide("rejected")}
              disabled={isPending}
              className="flex-1 py-2.5 bg-red-600 text-white text-sm font-medium rounded-lg hover:bg-red-700 disabled:opacity-50 flex items-center justify-center gap-2"
            >
              {isPending ? <Loader2 className="w-4 h-4 animate-spin" /> : <XCircle className="w-4 h-4" />}
              Reject
            </button>
          </div>
        </div>
      )}
      {status === "awaiting_approval" && !canDecide && !runStatus && (
        <p className="text-xs text-gray-500 border-t border-gray-100 pt-4">
          Awaiting an independent reviewer (separation of duties — owners cannot decide on their own idea).
        </p>
      )}

      {runStatus && (
        <div className={`rounded-lg px-4 py-3 text-sm font-medium border
          ${runStatus.status === "approved" ? "bg-green-50 text-green-700 border-green-200" :
            runStatus.status === "edited" ? "bg-amber-50 text-amber-800 border-amber-200" :
            "bg-red-50 text-red-700 border-red-200"}`}>
          {runStatus.message}
        </div>
      )}
    </div>
  );
}


// ── Business Case Panel ───────────────────────────────────────

const BC_RECO_STYLE: Record<string, string> = {
  go:    "bg-green-50 text-green-700 border-green-200",
  hold:  "bg-yellow-50 text-yellow-700 border-yellow-200",
  no_go: "bg-red-50 text-red-700 border-red-200",
};

function BusinessCasePanel({
  businessCase,
  status,
  ideaId,
  canDecide,
  onEditRerun,
}: {
  businessCase: BusinessCaseOutput;
  status: string;
  ideaId: string;
  canDecide: boolean;
  onEditRerun?: (feedback: string) => void;
}) {
  const qc = useQueryClient();
  const [comment, setComment] = useState("");
  const [runStatus, setRunStatus] = useState<RunResponse | null>(null);

  const { mutate: decide, isPending } = useMutation({
    mutationFn: (decision: "approved" | "rejected" | "edited") =>
      submitBusinessDecision(ideaId, decision, comment),
    onSuccess: (res, decision) => {
      setRunStatus(res);
      qc.invalidateQueries({ queryKey: ["idea", ideaId] });
      qc.invalidateQueries({ queryKey: ["idea-costs", ideaId] });
      qc.invalidateQueries({ queryKey: ["idea-pipeline", ideaId] });
      qc.invalidateQueries({ queryKey: ["idea-approvals", ideaId] });
      if (decision === "edited" && comment.trim() && onEditRerun) {
        onEditRerun(comment.trim());
      }
    },
  });

  const scoreColor =
    businessCase.viability_score >= 7 ? "text-green-600" :
    businessCase.viability_score >= 5 ? "text-yellow-600" : "text-red-600";

  return (
    <div className="bg-white rounded-2xl border border-gray-100 p-6 shadow-sm space-y-5">
      <div className="flex items-center gap-2">
        <Briefcase className="w-5 h-5 text-emerald-600" />
        <h2 className="font-semibold text-gray-900">Business Case</h2>
        <span className={`ml-auto text-2xl font-bold ${scoreColor}`}>
          {businessCase.viability_score}<span className="text-sm font-normal text-gray-400">/10</span>
        </span>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <div className="bg-emerald-50 rounded-xl px-4 py-3">
          <p className="text-xs font-semibold text-emerald-500 uppercase tracking-wide mb-1">Cost (Python)</p>
          <p className="text-sm font-medium text-emerald-900">{businessCase.estimated_cost_eur}</p>
        </div>
        <div className="bg-blue-50 rounded-xl px-4 py-3">
          <p className="text-xs font-semibold text-blue-500 uppercase tracking-wide mb-1">Revenue Y1 (Python)</p>
          <p className="text-sm font-medium text-blue-900">{businessCase.estimated_revenue_yr1}</p>
        </div>
        <div className="bg-amber-50 rounded-xl px-4 py-3">
          <p className="text-xs font-semibold text-amber-500 uppercase tracking-wide mb-1">Break-even (Python)</p>
          <p className="text-sm font-medium text-amber-900">
            {businessCase.break_even_label
              ?? (businessCase.break_even_months == null
                ? "Not within horizon"
                : `${businessCase.break_even_months} months`)}
          </p>
        </div>
      </div>

      {businessCase.price_conflict && (
        <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-800 font-medium">
          {businessCase.price_conflict}
        </div>
      )}

      {(businessCase.price_per_month != null || (businessCase.cost_items?.length ?? 0) > 0) && (
        <div className="rounded-xl border border-emerald-100 bg-emerald-50/40 px-4 py-3 space-y-2">
          <p className="text-xs font-semibold text-emerald-700 uppercase tracking-wide">
            LLM assumptions {businessCase.computed_by === "python" ? "→ computed by Python" : ""}
          </p>
          {businessCase.price_per_month != null && (
            <p className="text-xs text-gray-700">
              Price €{businessCase.price_per_month}/mo
              {businessCase.price_source ? (
                <span className="ml-1.5 text-[10px] uppercase tracking-wide bg-white border border-emerald-200 text-emerald-700 px-1.5 py-0.5 rounded">
                  {businessCase.price_source}
                </span>
              ) : null}
              {businessCase.owner_stated_price_eur != null ? (
                <span className="ml-1.5 text-[10px] text-gray-500">
                  (owner stated €{businessCase.owner_stated_price_eur})
                </span>
              ) : null}
            </p>
          )}
          {(businessCase.cost_items ?? []).map((c, i) => (
            <p key={i} className="text-xs text-gray-600 flex items-center gap-2 flex-wrap">
              <span>{c.name}: €{Number(c.amount_eur).toLocaleString()}</span>
              {c.cost_type ? (
                <span className="text-[10px] uppercase tracking-wide bg-white border border-emerald-200 text-emerald-700 px-1.5 py-0.5 rounded">
                  {c.cost_type}
                </span>
              ) : null}
              <span className="text-[10px] uppercase tracking-wide bg-white border border-gray-200 text-gray-600 px-1.5 py-0.5 rounded">
                {c.source}
              </span>
            </p>
          ))}
        </div>
      )}

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <div>
          <div className="flex items-center gap-1.5 mb-2">
            <Wallet className="w-4 h-4 text-emerald-500" />
            <span className="text-xs font-semibold text-gray-700 uppercase tracking-wide">Assumptions</span>
          </div>
          <ul className="space-y-1">
            {businessCase.key_assumptions.map((a, i) => (
              <li key={i} className="text-xs text-gray-600 flex gap-1.5">
                <span className="text-emerald-400 mt-0.5">•</span> {a}
              </li>
            ))}
          </ul>
        </div>
        <div>
          <div className="flex items-center gap-1.5 mb-2">
            <AlertTriangle className="w-4 h-4 text-orange-400" />
            <span className="text-xs font-semibold text-gray-700 uppercase tracking-wide">Risks</span>
          </div>
          <ul className="space-y-1">
            {businessCase.risk_factors.map((r, i) => (
              <li key={i} className="text-xs text-gray-600 flex gap-1.5">
                <span className="text-orange-400 mt-0.5">•</span> {r}
              </li>
            ))}
          </ul>
        </div>
      </div>

      <div className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-sm font-medium border
        ${BC_RECO_STYLE[businessCase.recommendation] ?? "bg-gray-50 text-gray-700 border-gray-200"}`}>
        {businessCase.recommendation === "go"    && <><CheckCircle className="w-4 h-4" /> Recommended: Go</>}
        {businessCase.recommendation === "hold"  && <><AlertTriangle className="w-4 h-4" /> Recommended: Hold</>}
        {businessCase.recommendation === "no_go" && <><XCircle className="w-4 h-4" /> Recommended: No-Go</>}
      </div>

      {status === "awaiting_approval" && canDecide && !runStatus && (
        <div className="border-t border-gray-100 pt-5 space-y-3">
          <p className="text-sm font-medium text-gray-700">Your decision on business case:</p>
          <textarea
            value={comment}
            onChange={(e) => setComment(e.target.value)}
            placeholder="Comment required for Edit; optional for Approve/Reject..."
            rows={2}
            className="w-full px-3 py-2 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-emerald-500 resize-none"
          />
          <div className="flex flex-col sm:flex-row gap-3">
            <button
              onClick={() => decide("approved")}
              disabled={isPending}
              className="flex-1 py-2.5 bg-green-600 text-white text-sm font-medium rounded-lg hover:bg-green-700 disabled:opacity-50 flex items-center justify-center gap-2"
            >
              {isPending ? <Loader2 className="w-4 h-4 animate-spin" /> : <CheckCircle className="w-4 h-4" />}
              Approve
            </button>
            <button
              onClick={() => decide("edited")}
              disabled={isPending || !comment.trim()}
              className="flex-1 py-2.5 bg-amber-500 text-white text-sm font-medium rounded-lg hover:bg-amber-600 disabled:opacity-50 flex items-center justify-center gap-2"
              title="Requires a comment — agent will re-run with your feedback"
            >
              {isPending ? <Loader2 className="w-4 h-4 animate-spin" /> : <AlertTriangle className="w-4 h-4" />}
              Request Edit
            </button>
            <button
              onClick={() => decide("rejected")}
              disabled={isPending}
              className="flex-1 py-2.5 bg-red-600 text-white text-sm font-medium rounded-lg hover:bg-red-700 disabled:opacity-50 flex items-center justify-center gap-2"
            >
              {isPending ? <Loader2 className="w-4 h-4 animate-spin" /> : <XCircle className="w-4 h-4" />}
              Reject
            </button>
          </div>
        </div>
      )}
      {status === "awaiting_approval" && !canDecide && !runStatus && (
        <p className="text-xs text-gray-500 border-t border-gray-100 pt-4">
          Awaiting an independent reviewer (separation of duties — owners cannot decide on their own idea).
        </p>
      )}

      {runStatus && (
        <div className={`rounded-lg px-4 py-3 text-sm font-medium border
          ${runStatus.status === "approved" ? "bg-green-50 text-green-700 border-green-200" :
            runStatus.status === "edited" ? "bg-amber-50 text-amber-800 border-amber-200" :
            "bg-red-50 text-red-700 border-red-200"}`}>
          {runStatus.message}
        </div>
      )}
    </div>
  );
}


// ── Cost / Ops Panel ──────────────────────────────────────────

function ApprovalHistoryPanel({ items }: { items: ApprovalHistoryItem[] }) {
  if (items.length === 0) {
    return (
      <div className="bg-white rounded-2xl border border-gray-100 p-5 shadow-sm">
        <div className="flex items-center gap-2 mb-1">
          <Shield className="w-4 h-4 text-gray-500" />
          <h2 className="text-sm font-semibold text-gray-900">Approval History</h2>
        </div>
        <p className="text-xs text-gray-500">No human decisions recorded yet.</p>
      </div>
    );
  }

  const decisionStyle: Record<string, string> = {
    approved:  "bg-green-100 text-green-700",
    rejected:  "bg-red-100 text-red-700",
    edited:    "bg-amber-100 text-amber-800",
    send_back: "bg-violet-100 text-violet-800",
  };

  return (
    <div className="bg-white rounded-2xl border border-gray-100 p-5 shadow-sm space-y-3">
      <div className="flex items-center gap-2">
        <Shield className="w-4 h-4 text-gray-500" />
        <h2 className="text-sm font-semibold text-gray-900">Approval History</h2>
        <span className="ml-auto text-[10px] uppercase tracking-wide text-gray-400 font-semibold">
          {items.length} decision{items.length === 1 ? "" : "s"}
        </span>
      </div>

      <ul className="space-y-2.5">
        {items.map((a) => (
          <li key={a.id} className="border border-gray-100 rounded-xl px-3 py-2.5">
            <div className="flex flex-wrap items-center gap-2 mb-1">
              <span className="text-xs font-medium text-gray-800">
                {STAGE_META[a.stage]?.label ?? a.stage}
              </span>
              <span className="text-[10px] text-gray-400">run #{a.run_number}</span>
              <span className={`text-[10px] font-semibold px-2 py-0.5 rounded-full ${decisionStyle[a.decision] ?? "bg-gray-100 text-gray-600"}`}>
                {a.decision}
              </span>
              <span className="ml-auto text-[10px] text-gray-400">
                {new Date(a.decided_at).toLocaleString()}
              </span>
            </div>
            <p className="text-[11px] text-gray-500">
              by {a.decided_by_name ?? a.decided_by_email ?? "unknown"}
            </p>
            {a.decision === "send_back" && a.edit_payload?.send_back_to != null && (
              <p className="mt-1 text-[11px] text-violet-700 font-medium">
                → {(STAGE_META[String(a.edit_payload.send_back_to)]?.label
                  ?? String(a.edit_payload.send_back_to))}
              </p>
            )}
            {a.edit_payload?.override === true && (
              <p className="mt-1 text-[11px] text-orange-700 font-medium">
                Override
                {a.edit_payload.agent_recommendation != null
                  ? ` (agent: ${String(a.edit_payload.agent_recommendation)})`
                  : ""}
              </p>
            )}
            {a.comment && (
              <p className="mt-1.5 text-xs text-gray-600 bg-gray-50 rounded-lg px-2.5 py-1.5">
                {a.comment}
              </p>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}


function UnderTheHoodPanel({ ideaId }: { ideaId: string }) {
  const qc = useQueryClient();
  const { data, isLoading } = useQuery({
    queryKey: ["under-the-hood", ideaId],
    queryFn: () => getUnderTheHood(ideaId),
  });
  const verify = useMutation({
    mutationFn: () => verifyAuditLog(ideaId),
  });
  const fp = useMutation({
    mutationFn: (eventId: string) => reportGuardrailFalsePositive(ideaId, eventId),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["under-the-hood", ideaId] }),
  });

  return (
    <div className="bg-white rounded-2xl border border-gray-100 p-5 shadow-sm space-y-4">
      <div className="flex items-center gap-2">
        <Cpu className="w-4 h-4 text-gray-500" />
        <h2 className="text-sm font-semibold text-gray-900">Under the hood</h2>
      </div>
      {isLoading && <p className="text-xs text-gray-500">Loading timeline…</p>}
      {data && (
        <>
          <div>
            <p className="text-[10px] uppercase tracking-wide text-gray-400 font-semibold mb-2">
              Agent / LLM calls
            </p>
            <ul className="space-y-1.5 max-h-48 overflow-y-auto">
              {data.llm_calls.length === 0 && (
                <li className="text-xs text-gray-500">No LLM calls recorded (example snapshot or not started).</li>
              )}
              {data.llm_calls.map((c) => (
                <li key={c.id} className="text-xs text-gray-700 font-mono border border-gray-50 rounded-lg px-2 py-1.5">
                  <span className="text-gray-500">{c.stage ?? "—"}</span>
                  {" · "}
                  {c.provider}/{c.model}
                  {" · "}
                  {c.latency_ms}ms
                  {" · "}
                  in={c.tokens_in} out={c.tokens_out}
                  {c.is_fallback ? " · fallback" : ""}
                  {" · "}
                  {c.status}
                </li>
              ))}
            </ul>
          </div>
          <div>
            <p className="text-[10px] uppercase tracking-wide text-gray-400 font-semibold mb-2">
              Guardrail
            </p>
            <ul className="space-y-1.5 max-h-40 overflow-y-auto">
              {data.guardrail_events.length === 0 && (
                <li className="text-xs text-gray-500">No guardrail events yet.</li>
              )}
              {data.guardrail_events.map((g) => (
                <li key={g.id} className="text-xs text-gray-700 flex flex-wrap items-center gap-2 border border-gray-50 rounded-lg px-2 py-1.5">
                  <span className="font-medium">{g.checkpoint}</span>
                  <span className={g.decision === "allow" ? "text-green-700" : "text-red-700"}>
                    {g.decision}
                  </span>
                  {g.score != null && (
                    <span className="text-gray-500">score {g.score.toFixed(3)}</span>
                  )}
                  <span className="text-gray-500">tau {g.tau}</span>
                  <span className="text-gray-500">{g.variant} INT8</span>
                  <span className="text-gray-400">{g.latency_ms}ms</span>
                  {!g.false_positive && g.decision !== "allow" && (
                    <button
                      type="button"
                      onClick={() => fp.mutate(g.id)}
                      className="text-[10px] text-amber-700 underline"
                    >
                      Report false positive
                    </button>
                  )}
                  {g.false_positive && (
                    <span className="text-[10px] text-amber-600">FP reported</span>
                  )}
                </li>
              ))}
            </ul>
            {fp.isError && (
              <p className="mt-2 text-xs text-red-600">
                {fp.error instanceof Error
                  ? fp.error.message
                  : "Could not save that report. Try again later."}
              </p>
            )}
          </div>
          <button
            type="button"
            onClick={() => verify.mutate()}
            className="w-full py-2 text-sm font-medium rounded-lg border border-gray-200 hover:bg-gray-50"
          >
            {verify.isPending ? "Verifying…" : "Verify audit log"}
          </button>
          {verify.data && (
            <p className={`text-xs rounded-lg px-2.5 py-1.5 ${verify.data.ok ? "bg-green-50 text-green-800" : "bg-red-50 text-red-800"}`}>
              {verify.data.ok ? "OK — " : "Broken — "}
              {verify.data.detail}
            </p>
          )}
        </>
      )}
    </div>
  );
}

function EvidencePanel({ ideaId }: { ideaId: string }) {
  const { data, isLoading } = useQuery({
    queryKey: ["evidence", ideaId],
    queryFn: () => getEvidence(ideaId),
  });
  if (isLoading) return null;
  if (!data) return null;
  if (data.sourced_facts.length === 0 && data.model_estimates.length === 0) return null;
  return (
    <div className="bg-white rounded-2xl border border-gray-100 p-5 shadow-sm space-y-3">
      <h2 className="text-sm font-semibold text-gray-900">Evidence</h2>
      {data.sourced_facts.length > 0 && (
        <div>
          <p className="text-[10px] uppercase tracking-wide text-emerald-700 font-semibold mb-1">
            Sourced facts
          </p>
          <ul className="space-y-1">
            {data.sourced_facts.map((f) => (
              <li key={f.id} className="text-xs text-gray-700">
                {f.claim}
                {f.source_url && (
                  <>
                    <a href={f.source_url} target="_blank" rel="noreferrer" className="ml-1 text-indigo-600 underline">
                      source
                    </a>
                    <span
                      className="ml-1 inline-flex items-center rounded bg-amber-50 px-1.5 py-0.5 text-[10px] font-medium text-amber-800 border border-amber-200"
                      title="URL came from an unverified web search snippet"
                    >
                      unverified
                    </span>
                  </>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
      {data.model_estimates.length > 0 && (
        <div>
          <p className="text-[10px] uppercase tracking-wide text-amber-700 font-semibold mb-1">
            Model estimates
          </p>
          <ul className="space-y-1">
            {data.model_estimates.map((f) => (
              <li key={f.id} className="text-xs text-gray-600">{f.claim}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

function CostPanel({ costs }: { costs: IdeaCostResponse }) {
  if (costs.total_calls === 0) {
    return (
      <div className="bg-white rounded-2xl border border-gray-100 p-5 shadow-sm">
        <div className="flex items-center gap-2 mb-1">
          <Activity className="w-4 h-4 text-gray-500" />
          <h2 className="text-sm font-semibold text-gray-900">LLM Usage</h2>
        </div>
        <p className="text-xs text-gray-500">No LLM calls logged for this idea yet.</p>
      </div>
    );
  }

  return (
    <div className="bg-white rounded-2xl border border-gray-100 p-5 shadow-sm space-y-4">
      <div className="flex items-center gap-2">
        <Activity className="w-4 h-4 text-gray-500" />
        <h2 className="text-sm font-semibold text-gray-900">LLM Usage / Cost</h2>
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        <div className="bg-gray-50 rounded-lg px-3 py-2">
          <p className="text-[10px] uppercase tracking-wide text-gray-400 font-semibold">Calls</p>
          <p className="text-sm font-semibold text-gray-900">{costs.total_calls}</p>
        </div>
        <div className="bg-gray-50 rounded-lg px-3 py-2">
          <p className="text-[10px] uppercase tracking-wide text-gray-400 font-semibold">Tokens</p>
          <p className="text-sm font-semibold text-gray-900">
            {costs.total_tokens_in + costs.total_tokens_out}
          </p>
        </div>
        <div className="bg-gray-50 rounded-lg px-3 py-2">
          <p className="text-[10px] uppercase tracking-wide text-gray-400 font-semibold">
            Cost{costs.cost_is_estimated !== false ? " (estimated)" : ""}
          </p>
          <p className="text-sm font-semibold text-gray-900">€{costs.total_cost_eur.toFixed(4)}</p>
        </div>
        <div className="bg-gray-50 rounded-lg px-3 py-2">
          <p className="text-[10px] uppercase tracking-wide text-gray-400 font-semibold">Latency</p>
          <p className="text-sm font-semibold text-gray-900">{costs.total_latency_ms}ms</p>
        </div>
      </div>

      {costs.by_stage.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="text-left text-gray-400 border-b border-gray-100">
                <th className="pb-2 font-medium">Stage</th>
                <th className="pb-2 font-medium">Calls</th>
                <th className="pb-2 font-medium">Tokens</th>
                <th className="pb-2 font-medium">€</th>
                <th className="pb-2 font-medium">Provider</th>
              </tr>
            </thead>
            <tbody>
              {costs.by_stage.map((s) => (
                <tr key={s.stage} className="border-b border-gray-50 text-gray-700">
                  <td className="py-2">{STAGE_META[s.stage]?.label ?? s.stage}</td>
                  <td className="py-2">{s.calls}</td>
                  <td className="py-2">{s.tokens_in + s.tokens_out}</td>
                  <td className="py-2">{s.cost_eur.toFixed(4)}</td>
                  <td className="py-2">{s.providers.join(", ")}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {(costs.calls?.length ?? 0) > 0 && (
        <div className="overflow-x-auto">
          <p className="text-[10px] uppercase tracking-wide text-gray-400 font-semibold mb-2">
            Per call
          </p>
          <table className="w-full text-xs">
            <thead>
              <tr className="text-left text-gray-400 border-b border-gray-100">
                <th className="pb-2 font-medium">Stage</th>
                <th className="pb-2 font-medium">Provider</th>
                <th className="pb-2 font-medium">Model</th>
                <th className="pb-2 font-medium">Status</th>
                <th className="pb-2 font-medium">ms</th>
              </tr>
            </thead>
            <tbody>
              {costs.calls.map((c) => (
                <tr key={c.id} className="border-b border-gray-50 text-gray-700">
                  <td className="py-2">{STAGE_META[c.stage]?.label ?? c.stage}</td>
                  <td className="py-2">
                    <span className="inline-flex items-center gap-1.5">
                      {c.provider}
                      {c.is_mock && (
                        <span className="rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase bg-amber-100 text-amber-800 border border-amber-200">
                          MOCK
                        </span>
                      )}
                    </span>
                  </td>
                  <td className="py-2 font-mono text-[11px]">{c.model}</td>
                  <td className="py-2">
                    <span className={c.status === "success" || c.status === "fallback_used" ? "text-green-700" : "text-red-600"}>
                      {c.status}
                    </span>
                    {c.error_message && (
                      <p className="text-[10px] text-red-500 mt-0.5 max-w-xs truncate" title={c.error_message}>
                        {c.error_message}
                      </p>
                    )}
                  </td>
                  <td className="py-2">{c.latency_ms}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}


// ── Critic Panel ──────────────────────────────────────────────

const RISK_COLOR: Record<string, string> = {
  low:    "bg-green-100 text-green-700",
  medium: "bg-yellow-100 text-yellow-700",
  high:   "bg-red-100 text-red-700",
};

const CRITIC_RECO_STYLE: Record<string, string> = {
  advance: "bg-green-50 text-green-700 border-green-200",
  revise:  "bg-yellow-50 text-yellow-700 border-yellow-200",
  kill:    "bg-red-50 text-red-700 border-red-200",
};

function CriticPanel({
  critique,
  status,
  ideaId,
  canDecide,
  onEditRerun,
  onSendBack,
}: {
  critique: CriticOutput;
  status: string;
  ideaId: string;
  canDecide: boolean;
  onEditRerun?: (feedback: string) => void;
  onSendBack?: (target: SendBackTarget, feedback: string) => void;
}) {
  const qc = useQueryClient();
  const [comment, setComment] = useState("");
  const [sendBackTo, setSendBackTo] = useState<SendBackTarget>("business_case");
  const [runStatus, setRunStatus] = useState<RunResponse | null>(null);

  const needsOverrideReason =
    critique.recommendation === "revise" || critique.recommendation === "kill";

  const { mutate: decide, isPending } = useMutation({
    mutationFn: (decision: CriticDecision) =>
      submitCriticDecision(
        ideaId,
        decision,
        comment,
        decision === "send_back" ? sendBackTo : null
      ),
    onSuccess: (res, decision) => {
      setRunStatus(res);
      qc.invalidateQueries({ queryKey: ["idea", ideaId] });
      qc.invalidateQueries({ queryKey: ["idea-costs", ideaId] });
      qc.invalidateQueries({ queryKey: ["idea-pipeline", ideaId] });
      qc.invalidateQueries({ queryKey: ["idea-approvals", ideaId] });
      if (decision === "edited" && comment.trim() && onEditRerun) {
        onEditRerun(comment.trim());
      }
      if (decision === "send_back" && res.send_back_to && res.send_back_feedback && onSendBack) {
        onSendBack(res.send_back_to as SendBackTarget, res.send_back_feedback);
      }
    },
  });

  const scoreColor =
    critique.confidence_in_pipeline >= 7 ? "text-green-600" :
    critique.confidence_in_pipeline >= 5 ? "text-yellow-600" : "text-red-600";

  return (
    <div className="bg-white rounded-2xl border border-gray-100 p-6 shadow-sm space-y-5">
      <div className="flex items-center gap-2">
        <Search className="w-5 h-5 text-rose-600" />
        <h2 className="font-semibold text-gray-900">Critic Review</h2>
        <span className={`ml-2 text-xs font-medium px-2 py-0.5 rounded-full ${RISK_COLOR[critique.overall_risk]}`}>
          risk: {critique.overall_risk}
        </span>
        <span className={`ml-auto text-2xl font-bold ${scoreColor}`}>
          {critique.confidence_in_pipeline}<span className="text-sm font-normal text-gray-400">/10</span>
        </span>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <div>
          <p className="text-xs font-semibold text-gray-700 uppercase tracking-wide mb-2">Weaknesses</p>
          <ul className="space-y-1">
            {critique.weaknesses.map((w, i) => (
              <li key={i} className="text-xs text-gray-600 flex gap-1.5">
                <span className="text-rose-400 mt-0.5">•</span> {w}
              </li>
            ))}
          </ul>
        </div>
        <div>
          <p className="text-xs font-semibold text-gray-700 uppercase tracking-wide mb-2">Missing Info</p>
          <ul className="space-y-1">
            {critique.missing_info.map((m, i) => (
              <li key={i} className="text-xs text-gray-600 flex gap-1.5">
                <span className="text-orange-400 mt-0.5">•</span> {m}
              </li>
            ))}
          </ul>
        </div>
      </div>

      {critique.contradictions.length > 0 && (
        <div>
          <p className="text-xs font-semibold text-gray-700 uppercase tracking-wide mb-2">Contradictions</p>
          <ul className="space-y-1">
            {critique.contradictions.map((c, i) => (
              <li key={i} className="text-xs text-gray-600 flex gap-1.5">
                <span className="text-red-400 mt-0.5">•</span>
                {typeof c === "string" ? (
                  c
                ) : (
                  <span>
                    {c.issue}{" "}
                    <span className="text-gray-400 font-mono">
                      [{c.a.agent}.{c.a.field} vs {c.b.agent}.{c.b.field}]
                    </span>
                  </span>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-sm font-medium border
        ${CRITIC_RECO_STYLE[critique.recommendation] ?? "bg-gray-50 text-gray-700 border-gray-200"}`}>
        {critique.recommendation === "advance" && <><CheckCircle className="w-4 h-4" /> Recommended: Advance</>}
        {critique.recommendation === "revise"  && <><AlertTriangle className="w-4 h-4" /> Recommended: Revise</>}
        {critique.recommendation === "kill"    && <><XCircle className="w-4 h-4" /> Recommended: Kill</>}
      </div>

      {status === "awaiting_approval" && canDecide && !runStatus && (
        <div className="border-t border-gray-100 pt-5 space-y-3">
          <p className="text-sm font-medium text-gray-700">Your decision on critic review:</p>
          <textarea
            value={comment}
            onChange={(e) => setComment(e.target.value)}
            placeholder={
              needsOverrideReason
                ? "Comment required for Edit / Send back / Override Approve..."
                : "Comment required for Edit / Send back; optional for Approve/Reject..."
            }
            rows={2}
            className="w-full px-3 py-2 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-rose-500 resize-none"
          />

          {needsOverrideReason && (
            <div className="rounded-xl border border-violet-200 bg-violet-50/60 px-3 py-3 space-y-2">
              <p className="text-xs font-semibold text-violet-800 uppercase tracking-wide">
                Send back to earlier stage
              </p>
              <select
                value={sendBackTo}
                onChange={(e) => setSendBackTo(e.target.value as SendBackTarget)}
                className="w-full px-3 py-2 border border-violet-200 rounded-lg text-sm bg-white focus:outline-none focus:ring-2 focus:ring-violet-500"
              >
                {SEND_BACK_TARGETS.map((s) => (
                  <option key={s} value={s}>
                    {STAGE_META[s]?.label ?? s}
                  </option>
                ))}
              </select>
              <button
                onClick={() => decide("send_back")}
                disabled={isPending || !comment.trim()}
                className="w-full py-2.5 bg-violet-600 text-white text-sm font-medium rounded-lg hover:bg-violet-700 disabled:opacity-50 flex items-center justify-center gap-2"
              >
                {isPending ? <Loader2 className="w-4 h-4 animate-spin" /> : <ArrowLeft className="w-4 h-4" />}
                Send back → {STAGE_META[sendBackTo]?.label ?? sendBackTo}
              </button>
            </div>
          )}

          {needsOverrideReason && (
            <p className="text-[11px] text-orange-700 bg-orange-50 border border-orange-100 rounded-lg px-2.5 py-1.5">
              Agent recommends <strong>{critique.recommendation}</strong>. Approving requires an override reason in the comment.
            </p>
          )}

          <div className="flex flex-col sm:flex-row gap-3">
            <button
              onClick={() => decide("approved")}
              disabled={isPending || (needsOverrideReason && !comment.trim())}
              className="flex-1 py-2.5 bg-green-600 text-white text-sm font-medium rounded-lg hover:bg-green-700 disabled:opacity-50 flex items-center justify-center gap-2"
              title={needsOverrideReason ? "Override requires a comment" : undefined}
            >
              {isPending ? <Loader2 className="w-4 h-4 animate-spin" /> : <CheckCircle className="w-4 h-4" />}
              {needsOverrideReason ? "Override → Venture Ready" : "Approve → Venture Ready"}
            </button>
            <button
              onClick={() => decide("edited")}
              disabled={isPending || !comment.trim()}
              className="flex-1 py-2.5 bg-amber-500 text-white text-sm font-medium rounded-lg hover:bg-amber-600 disabled:opacity-50 flex items-center justify-center gap-2"
              title="Requires a comment — critic will re-run with your feedback"
            >
              {isPending ? <Loader2 className="w-4 h-4 animate-spin" /> : <AlertTriangle className="w-4 h-4" />}
              Re-run Critic
            </button>
            <button
              onClick={() => decide("rejected")}
              disabled={isPending}
              className="flex-1 py-2.5 bg-red-600 text-white text-sm font-medium rounded-lg hover:bg-red-700 disabled:opacity-50 flex items-center justify-center gap-2"
            >
              {isPending ? <Loader2 className="w-4 h-4 animate-spin" /> : <XCircle className="w-4 h-4" />}
              Reject
            </button>
          </div>
        </div>
      )}
      {status === "awaiting_approval" && !canDecide && !runStatus && (
        <p className="text-xs text-gray-500 border-t border-gray-100 pt-4">
          Awaiting an independent reviewer (separation of duties — owners cannot decide on their own idea).
        </p>
      )}

      {runStatus && (
        <div className={`rounded-lg px-4 py-3 text-sm font-medium border
          ${runStatus.status === "approved" ? "bg-green-50 text-green-700 border-green-200" :
            runStatus.status === "edited" ? "bg-amber-50 text-amber-800 border-amber-200" :
            "bg-red-50 text-red-700 border-red-200"}`}>
          {runStatus.message}
        </div>
      )}
    </div>
  );
}


// ── Main Page ────────────────────────────────────────────────

function IdeaDetailContent() {
  const { id } = useParams<{ id: string }>();
  const { user, loading: authLoading, ensureGuest } = useAuth();
  const qc = useQueryClient();

  useEffect(() => {
    if (authLoading || user) return;
    ensureGuest().catch(() => undefined);
  }, [authLoading, user, ensureGuest]);

  // SSE streams
  const intakeStream   = useIntakeStream();
  const stream         = useEvaluationStream();
  const marketStream   = useMarketStream();
  const businessStream = useBusinessStream();
  const criticStream   = useCriticStream();

  const { data: idea, isLoading } = useQuery({
    queryKey: ["idea", id],
    queryFn: () => getIdea(id),
    enabled: !!user,
    // بعد انتهاء الـ stream نعيد تحديث الفكرة تلقائياً
    refetchInterval: stream.isStreaming ? 2000 : false,
  });

  const { data: costs } = useQuery({
    queryKey: ["idea-costs", id],
    queryFn: () => getIdeaCosts(id),
    enabled: !!user && !!id,
    // نحدّث التكلفة بعد انتهاء أي stream
    refetchInterval:
      stream.isStreaming || marketStream.isStreaming ||
      businessStream.isStreaming || criticStream.isStreaming ||
      intakeStream.isStreaming
        ? 3000
        : false,
  });

  const { data: pipeline } = useQuery({
    queryKey: ["idea-pipeline", id],
    queryFn: () => getIdeaPipeline(id),
    enabled: !!user && !!id,
    refetchInterval:
      stream.isStreaming || marketStream.isStreaming ||
      businessStream.isStreaming || criticStream.isStreaming ||
      intakeStream.isStreaming
        ? 3000
        : false,
  });

  const { data: demoStatus } = useQuery({
    queryKey: ["demo-status"],
    queryFn: getDemoStatus,
  });

  const anyStreaming =
    intakeStream.isStreaming ||
    stream.isStreaming ||
    marketStream.isStreaming ||
    businessStream.isStreaming ||
    criticStream.isStreaming;

  const { data: hoodData } = useQuery({
    queryKey: ["under-the-hood", id],
    queryFn: () => getUnderTheHood(id),
    enabled: !!user && !!id,
    refetchInterval: anyStreaming ? 3000 : false,
  });

  const activeStreamStage = intakeStream.isStreaming
    ? "intake"
    : stream.isStreaming
      ? "evaluation"
      : marketStream.isStreaming
        ? "market_analysis"
        : businessStream.isStreaming
          ? "business_case"
          : criticStream.isStreaming
            ? "critic"
            : null;

  const checkpointStates: Record<string, "allow" | "block" | "pending"> = {
    user_input: "pending",
    web_snippet: "pending",
    reviewer_comment: "pending",
  };
  for (const ev of hoodData?.guardrail_events ?? []) {
    if (ev.checkpoint in checkpointStates) {
      if (ev.decision !== "allow") {
        checkpointStates[ev.checkpoint] = "block";
      } else if (checkpointStates[ev.checkpoint] !== "block") {
        checkpointStates[ev.checkpoint] = "allow";
      }
    }
  }

  const { data: approvalHistory } = useQuery({
    queryKey: ["idea-approvals", id],
    queryFn: () => getIdeaApprovals(id),
    enabled: !!user && !!id,
  });

  // بعد انتهاء أي stream: حدّث costs + pipeline (refetchInterval يوقف مع isStreaming=false)
  useEffect(() => {
    if (!id) return;
    const done =
      intakeStream.status === "awaiting_approval" ||
      intakeStream.status === "completed" ||
      stream.status === "awaiting_approval" ||
      stream.status === "completed" ||
      marketStream.status === "awaiting_approval" ||
      marketStream.status === "completed" ||
      businessStream.status === "awaiting_approval" ||
      businessStream.status === "completed" ||
      criticStream.status === "awaiting_approval" ||
      criticStream.status === "completed";
    if (!done) return;
    qc.invalidateQueries({ queryKey: ["idea-costs", id] });
    qc.invalidateQueries({ queryKey: ["idea-pipeline", id] });
  }, [
    id,
    qc,
    intakeStream.status,
    stream.status,
    marketStream.status,
    businessStream.status,
    criticStream.status,
  ]);

  // بعد انتهاء الـ stream بنجاح نجدّد cache الفكرة
  const handleStartEvaluation = () => {
    stream.startStream(id);
    // نراقب الـ status في useEffect بدلاً من هنا
  };

  if (isLoading) return (
    <div className="min-h-screen bg-[#070c17] text-slate-100 dark-surface">
      <AppHeader maxWidth="4xl" />
      <div className="max-w-4xl mx-auto px-4 py-8 space-y-4">
        <div className="rounded-2xl border border-slate-200/80 bg-white p-6 animate-pulse space-y-4">
          <div className="h-6 w-2/5 rounded bg-slate-200" />
          <div className="h-4 w-4/5 rounded bg-slate-100" />
          <div className="flex gap-2">
            <div className="h-6 w-20 rounded-full bg-slate-100" />
            <div className="h-6 w-24 rounded-full bg-slate-100" />
            <div className="h-6 w-20 rounded-full bg-slate-100" />
          </div>
        </div>
      </div>
    </div>
  );

  if (!idea) return (
    <div className="min-h-screen bg-[#070c17] text-slate-100 dark-surface">
      <AppHeader maxWidth="4xl" />
      <div className="max-w-4xl mx-auto px-4 py-12 text-center text-sm text-slate-500">
        Idea not found.{" "}
        <Link href="/examples" className="text-cyan-700 font-medium underline">
          Browse examples
        </Link>
      </div>
    </div>
  );

  const stageMeta = STAGE_META[idea.current_stage];

  // مراحل stale بعد send-back: لا نعرض مخرجاتها القديمة (stream أو pipeline)
  const staleSet = new Set(pipeline?.stale_stages ?? []);

  // Stream له الأولوية؛ بعد refresh نعتمد على pipeline المحفوظ في DB
  const intakeResult = staleSet.has("intake")
    ? null
    : (intakeStream.intakeResult ?? pipeline?.intake_result ?? null);
  const evaluation = staleSet.has("evaluation")
    ? null
    : (stream.evaluation ?? pipeline?.evaluation ?? null);
  const marketAnalysis = staleSet.has("market_analysis")
    ? null
    : (marketStream.marketAnalysis ?? pipeline?.market_analysis ?? null);
  const businessCase = staleSet.has("business_case")
    ? null
    : (businessStream.businessCase ?? pipeline?.business_case ?? null);
  const critique = staleSet.has("critic")
    ? null
    : (criticStream.critique ?? pipeline?.critique ?? null);

  const intakeStatus = intakeStream.status
    ?? (pipeline?.awaiting_stage === "intake" ? "awaiting_approval" : null);
  const evalStatus = stream.status
    ?? (pipeline?.awaiting_stage === "evaluation" ? "awaiting_approval" : null);
  const marketStatus = marketStream.status
    ?? (pipeline?.awaiting_stage === "market_analysis" ? "awaiting_approval" : null);
  const businessStatus = businessStream.status
    ?? (pipeline?.awaiting_stage === "business_case" ? "awaiting_approval" : null);
  const criticStatus = criticStream.status
    ?? (pipeline?.awaiting_stage === "critic" ? "awaiting_approval" : null);

  const showIntakeResult   = !!intakeResult;
  const showResult         = !!evaluation;
  const showMarketResult   = !!marketAnalysis;
  const showBusinessResult = !!businessCase;
  const showCriticResult   = !!critique;

  const liveStreamError = (() => {
    const byStage: Record<string, { status: string | null; events: { type: string; message?: string }[] }> = {
      intake: intakeStream,
      evaluation: stream,
      market_analysis: marketStream,
      business_case: businessStream,
      critic: criticStream,
    };
    const s = byStage[idea.current_stage];
    if (!s || s.status !== "error") return null;
    const errEvt = [...s.events].reverse().find((e) => e.type === "error");
    return errEvt && "message" in errEvt ? (errEvt.message ?? "Stage failed") : "Stage failed";
  })();

  const failedError =
    liveStreamError
    ?? (pipeline?.failed_stage === idea.current_stage ? pipeline.failed_error : null);

  const stageBusy =
    intakeStream.isStreaming || stream.isStreaming ||
    marketStream.isStreaming || businessStream.isStreaming ||
    criticStream.isStreaming;

  const showStageFailure = !!failedError && !stageBusy;

  // SoD: reviewer/admin (not owner). Demo guest may decide on own non-example idea.
  const canDecide =
    !!user &&
    !idea.is_example &&
    (
      ((user.role === "reviewer" || user.role === "admin") && user.id !== idea.owner_id) ||
      (!!user.is_guest && user.id === idea.owner_id)
    );

  const retryCurrentStage = () => {
    qc.invalidateQueries({ queryKey: ["idea-pipeline", idea.id] });
    if (idea.current_stage === "intake") intakeStream.startStream(idea.id);
    else if (idea.current_stage === "evaluation") stream.startStream(idea.id);
    else if (idea.current_stage === "market_analysis") marketStream.startStream(idea.id);
    else if (idea.current_stage === "business_case") businessStream.startStream(idea.id);
    else if (idea.current_stage === "critic") criticStream.startStream(idea.id);
  };

  return (
    <div className="min-h-screen bg-[#070c17] text-slate-100 dark-surface">
      <AppHeader maxWidth="4xl" />

      <main className="max-w-4xl mx-auto px-4 py-6 sm:py-8 space-y-6">
        <div>
          <Link
            href={user?.is_guest ? "/examples" : "/ideas"}
            className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-500 hover:text-slate-900 transition-colors"
          >
            <ArrowLeft className="w-3.5 h-3.5" />
            {user?.is_guest ? "Back to Examples" : "Back to All Ideas"}
          </Link>
        </div>

        {/* Idea Header */}
        <div className="bg-white rounded-2xl border border-slate-200/80 p-5 sm:p-6 shadow-xs">
          <div className="flex flex-wrap items-start justify-between gap-3 mb-3">
            <h1 className="text-xl font-bold tracking-tight text-slate-900 leading-tight">{idea.title}</h1>
            <span className={`inline-flex items-center px-2.5 py-1 rounded-full text-xs font-medium flex-shrink-0 ${stageMeta?.color ?? "bg-slate-100 text-slate-700"}`}>
              {stageMeta?.label ?? idea.current_stage}
            </span>
          </div>
          <p className="text-sm text-slate-600 leading-relaxed mb-5">{idea.description}</p>

          {/* Stage Progress + Guardrail Checkpoints */}
          <div className="pt-1">
            <StageProgress
              current={idea.current_stage}
              checkpoints={checkpointStates}
              activeStreamStage={activeStreamStage}
            />
          </div>

          {staleSet.size > 0 && (
            <div className="mt-3 rounded-xl border border-amber-200 bg-amber-50 px-3 py-2.5 text-xs text-amber-900">
              <span className="font-semibold">Stale after send-back: </span>
              {[...staleSet]
                .map((s) => STAGE_META[s]?.label ?? s)
                .join(", ")}
              <span className="text-amber-700">
                {" "}— hidden until the pipeline re-runs those stages.
              </span>
            </div>
          )}
        </div>

        {idea.is_example && (
          <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-900">
            Pre-computed example — read-only.{" "}
            <Link href="/ideas/new" className="font-medium underline">
              Run your own idea
            </Link>{" "}
            to use Approve / Send back / Override.
          </div>
        )}

        {/* ── LLM cost / ops (Priority #4) ────────────────────── */}
        {costs && <CostPanel costs={costs} />}

        <UnderTheHoodPanel ideaId={idea.id} />
        <EvidencePanel ideaId={idea.id} />

        {/* ── HITL approval trail (Priority #1) ───────────────── */}
        {approvalHistory && (
          <ApprovalHistoryPanel items={approvalHistory.approvals} />
        )}

        {/* ── Stage failure + Retry (Priority #4) ─────────────── */}
        {showStageFailure && (
          <StageFailureBanner
            error={failedError!}
            onRetry={retryCurrentStage}
            busy={stageBusy}
          />
        )}

        {/* ── Intake button ──────────────────────────────────── */}
        {idea.current_stage === "intake" && !intakeStream.isStreaming && !showIntakeResult && !showStageFailure && (
          <div className="bg-slate-50 border border-slate-200 rounded-2xl p-6 text-center">
            <ClipboardList className="w-10 h-10 text-slate-400 mx-auto mb-3" />
            <p className="text-sm text-gray-600 mb-4">
              First: intake completeness check. Clarifying questions may be required before evaluation.
            </p>
            <button
              onClick={() => intakeStream.startStream(idea.id)}
              className="inline-flex items-center gap-2 px-6 py-2.5 bg-slate-700 text-white text-sm font-medium rounded-lg hover:bg-slate-800"
            >
              <ClipboardList className="w-4 h-4" /> Start Intake Check
            </button>
          </div>
        )}

        {intakeStream.events.length > 0 && (
          <div className="space-y-3">
            <div className="flex items-center gap-2">
              {intakeStream.isStreaming
                ? <Loader2 className="w-4 h-4 animate-spin text-slate-500" />
                : <ClipboardList className="w-4 h-4 text-slate-500" />}
              <span className="text-sm font-medium text-gray-700">
                {intakeStream.isStreaming ? "Checking intake completeness..." : "Intake check complete"}
              </span>
            </div>
            <div className="bg-gray-900 rounded-xl p-4 font-mono text-xs space-y-1.5">
              {intakeStream.events.map((e, i) => (
                <div key={i} className="flex items-start gap-2">
                  <span className="mt-0.5 flex-shrink-0">
                    {e.type === "error" ? <XCircle className="w-3.5 h-3.5 text-red-500" /> :
                     e.type === "awaiting_approval" ? <CheckCircle className="w-3.5 h-3.5 text-green-500" /> :
                     <Zap className="w-3.5 h-3.5 text-slate-400" />}
                  </span>
                  <span className="text-gray-300">
                    {"message" in e ? (e as {message:string}).message : e.type}
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}

        {idea.current_stage === "intake" && showIntakeResult && intakeResult && (
          <IntakePanel
            intake={intakeResult}
            status={intakeStatus ?? ""}
            ideaId={idea.id}
            canDecide={canDecide}
            isOwner={!!user && user.id === idea.owner_id}
            clarificationRound={Math.max(
              intakeStream.clarificationRound ?? 0,
              pipeline?.clarification_round ?? 0,
            )}
            onEditRerun={(feedback) => {
              qc.invalidateQueries({ queryKey: ["idea-pipeline", idea.id] });
              qc.invalidateQueries({ queryKey: ["idea-costs", idea.id] });
              intakeStream.startStream(idea.id, feedback);
            }}
            onOwnerAnswersRerun={() => {
              qc.invalidateQueries({ queryKey: ["idea-pipeline", idea.id] });
              qc.invalidateQueries({ queryKey: ["idea-costs", idea.id] });
              intakeStream.startStream(idea.id);
            }}
          />
        )}

        {/* ── Evaluate button — after intake approved ────────── */}
        {idea.current_stage === "evaluation" && !stream.isStreaming && !showResult && !showStageFailure && (
          <div className="bg-blue-50 border border-blue-200 rounded-2xl p-6 text-center">
            <Bot className="w-10 h-10 text-blue-400 mx-auto mb-3" />
            <p className="text-sm text-gray-600 mb-4">
              Intake approved. Ready for AI evaluation? A reviewer will approve or reject afterwards.
            </p>
            <button
              onClick={handleStartEvaluation}
              className="inline-flex items-center gap-2 px-6 py-2.5 bg-blue-600 text-white text-sm font-medium rounded-lg hover:bg-blue-700"
            >
              <Star className="w-4 h-4" /> Start AI Evaluation
            </button>
          </div>
        )}

        {/* ── SSE Live Progress Feed ──────────────────────────── */}
        {stream.events.length > 0 && (
          <div className="space-y-3">
            <div className="flex items-center gap-2">
              {stream.isStreaming
                ? <Loader2 className="w-4 h-4 animate-spin text-blue-500" />
                : <Zap className="w-4 h-4 text-blue-500" />}
              <span className="text-sm font-medium text-gray-700">
                {stream.isStreaming ? "AI is evaluating..." : "Evaluation complete"}
              </span>
            </div>
            <EventFeed events={stream.events as StreamEvent[]} />
          </div>
        )}

        {/* ── Evaluation result panel ─────────────────────────── */}
        {showResult && evaluation && (
          <EvaluationPanel
            similarSearchEnabled={demoStatus?.similar_search_enabled !== false}
            evaluation={evaluation}
            status={evalStatus ?? ""}
            ideaId={idea.id}
            canDecide={canDecide}
            onEditRerun={(feedback) => {
              qc.invalidateQueries({ queryKey: ["idea-pipeline", idea.id] });
              stream.startStream(idea.id, feedback);
            }}
          />
        )}

        {/* ── Market Analysis button — only after evaluation approved ── */}
        {idea.current_stage === "market_analysis" && !marketStream.isStreaming && !showMarketResult && !showStageFailure && (
          <div className="bg-indigo-50 border border-indigo-200 rounded-2xl p-6 text-center">
            <BarChart2 className="w-10 h-10 text-indigo-400 mx-auto mb-3" />
            <p className="text-sm text-gray-600 mb-4">
              Evaluation approved! Ready for market analysis. The AI will research market size,
              competitors, and opportunities.
            </p>
            <button
              onClick={() => marketStream.startStream(idea.id)}
              className="inline-flex items-center gap-2 px-6 py-2.5 bg-indigo-600 text-white text-sm font-medium rounded-lg hover:bg-indigo-700"
            >
              <TrendingUp className="w-4 h-4" /> Start Market Analysis
            </button>
          </div>
        )}

        {/* ── Market Analysis SSE Progress Feed ──────────────── */}
        {marketStream.events.length > 0 && (
          <div className="space-y-3">
            <div className="flex items-center gap-2">
              {marketStream.isStreaming
                ? <Loader2 className="w-4 h-4 animate-spin text-indigo-500" />
                : <BarChart2 className="w-4 h-4 text-indigo-500" />}
              <span className="text-sm font-medium text-gray-700">
                {marketStream.isStreaming ? "AI is analyzing market..." : "Market analysis complete"}
              </span>
            </div>
            <div className="bg-gray-900 rounded-xl p-4 font-mono text-xs space-y-1.5">
              {marketStream.events.map((e, i) => (
                <div key={i} className="flex items-start gap-2">
                  <span className="mt-0.5 flex-shrink-0">
                    {e.type === "error" ? <XCircle className="w-3.5 h-3.5 text-red-500" /> :
                     e.type === "awaiting_approval" ? <CheckCircle className="w-3.5 h-3.5 text-green-500" /> :
                     e.type === "llm_complete" ? <Clock className="w-3.5 h-3.5 text-green-500" /> :
                     e.type === "llm_started" ? <Cpu className="w-3.5 h-3.5 text-orange-400" /> :
                     <Zap className="w-3.5 h-3.5 text-indigo-400" />}
                  </span>
                  <span className={`${e.type === "error" ? "text-red-400" : e.type === "awaiting_approval" ? "text-green-400" : "text-gray-300"}`}>
                    {e.type === "llm_complete"
                      ? `✓ LLM done  provider=${(e as {provider:string}).provider}  ${(e as {latency_ms:number}).latency_ms}ms`
                      : "message" in e ? (e as {message:string}).message : e.type}
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* ── Market Analysis result panel ────────────────────── */}
        {showMarketResult && marketAnalysis && (
          <MarketAnalysisPanel
            market={marketAnalysis}
            status={marketStatus ?? ""}
            ideaId={idea.id}
            canDecide={canDecide}
            onEditRerun={(feedback) => {
              qc.invalidateQueries({ queryKey: ["idea-pipeline", idea.id] });
              marketStream.startStream(idea.id, feedback);
            }}
          />
        )}

        {/* ── Business Case button ────────────────────────────── */}
        {idea.current_stage === "business_case" && !businessStream.isStreaming && !showBusinessResult && !showStageFailure && (
          <div className="bg-emerald-50 border border-emerald-200 rounded-2xl p-6 text-center">
            <Briefcase className="w-10 h-10 text-emerald-400 mx-auto mb-3" />
            <p className="text-sm text-gray-600 mb-4">
              Market analysis approved! Ready for a rough business case — costs, revenue, and break-even.
            </p>
            <button
              onClick={() => businessStream.startStream(idea.id)}
              className="inline-flex items-center gap-2 px-6 py-2.5 bg-emerald-600 text-white text-sm font-medium rounded-lg hover:bg-emerald-700"
            >
              <Wallet className="w-4 h-4" /> Start Business Case
            </button>
          </div>
        )}

        {/* ── Business Case SSE Progress Feed ─────────────────── */}
        {businessStream.events.length > 0 && (
          <div className="space-y-3">
            <div className="flex items-center gap-2">
              {businessStream.isStreaming
                ? <Loader2 className="w-4 h-4 animate-spin text-emerald-500" />
                : <Briefcase className="w-4 h-4 text-emerald-500" />}
              <span className="text-sm font-medium text-gray-700">
                {businessStream.isStreaming ? "AI is building business case..." : "Business case complete"}
              </span>
            </div>
            <div className="bg-gray-900 rounded-xl p-4 font-mono text-xs space-y-1.5">
              {businessStream.events.map((e, i) => (
                <div key={i} className="flex items-start gap-2">
                  <span className="mt-0.5 flex-shrink-0">
                    {e.type === "error" ? <XCircle className="w-3.5 h-3.5 text-red-500" /> :
                     e.type === "awaiting_approval" ? <CheckCircle className="w-3.5 h-3.5 text-green-500" /> :
                     e.type === "llm_complete" ? <Clock className="w-3.5 h-3.5 text-green-500" /> :
                     e.type === "llm_started" ? <Cpu className="w-3.5 h-3.5 text-orange-400" /> :
                     <Zap className="w-3.5 h-3.5 text-emerald-400" />}
                  </span>
                  <span className={`${e.type === "error" ? "text-red-400" : e.type === "awaiting_approval" ? "text-green-400" : "text-gray-300"}`}>
                    {e.type === "llm_complete"
                      ? `✓ LLM done  provider=${(e as {provider:string}).provider}  ${(e as {latency_ms:number}).latency_ms}ms`
                      : "message" in e ? (e as {message:string}).message : e.type}
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* ── Business Case result panel ──────────────────────── */}
        {showBusinessResult && businessCase && (
          <BusinessCasePanel
            businessCase={businessCase}
            status={businessStatus ?? ""}
            ideaId={idea.id}
            canDecide={canDecide}
            onEditRerun={(feedback) => {
              qc.invalidateQueries({ queryKey: ["idea-pipeline", idea.id] });
              businessStream.startStream(idea.id, feedback);
            }}
          />
        )}

        {/* ── Critic button ───────────────────────────────────── */}
        {idea.current_stage === "critic" && !criticStream.isStreaming && !showCriticResult && !showStageFailure && (
          <div className="bg-rose-50 border border-rose-200 rounded-2xl p-6 text-center">
            <Search className="w-10 h-10 text-rose-400 mx-auto mb-3" />
            <p className="text-sm text-gray-600 mb-4">
              Business case approved! Ready for adversarial critic review of the full pipeline.
            </p>
            <button
              onClick={() => criticStream.startStream(idea.id)}
              className="inline-flex items-center gap-2 px-6 py-2.5 bg-rose-600 text-white text-sm font-medium rounded-lg hover:bg-rose-700"
            >
              <Search className="w-4 h-4" /> Start Critic Review
            </button>
          </div>
        )}

        {criticStream.events.length > 0 && (
          <div className="space-y-3">
            <div className="flex items-center gap-2">
              {criticStream.isStreaming
                ? <Loader2 className="w-4 h-4 animate-spin text-rose-500" />
                : <Search className="w-4 h-4 text-rose-500" />}
              <span className="text-sm font-medium text-gray-700">
                {criticStream.isStreaming ? "AI critic is reviewing..." : "Critic review complete"}
              </span>
            </div>
            <div className="bg-gray-900 rounded-xl p-4 font-mono text-xs space-y-1.5">
              {criticStream.events.map((e, i) => (
                <div key={i} className="flex items-start gap-2">
                  <span className="mt-0.5 flex-shrink-0">
                    {e.type === "error" ? <XCircle className="w-3.5 h-3.5 text-red-500" /> :
                     e.type === "awaiting_approval" ? <CheckCircle className="w-3.5 h-3.5 text-green-500" /> :
                     e.type === "llm_complete" ? <Clock className="w-3.5 h-3.5 text-green-500" /> :
                     e.type === "llm_started" ? <Cpu className="w-3.5 h-3.5 text-orange-400" /> :
                     <Zap className="w-3.5 h-3.5 text-rose-400" />}
                  </span>
                  <span className={`${e.type === "error" ? "text-red-400" : e.type === "awaiting_approval" ? "text-green-400" : "text-gray-300"}`}>
                    {e.type === "llm_complete"
                      ? `✓ LLM done  provider=${(e as {provider:string}).provider}  ${(e as {latency_ms:number}).latency_ms}ms`
                      : "message" in e ? (e as {message:string}).message : e.type}
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}

        {showCriticResult && critique && (
          <CriticPanel
            critique={critique}
            status={criticStatus ?? ""}
            ideaId={idea.id}
            canDecide={canDecide}
            onEditRerun={(feedback) => {
              qc.invalidateQueries({ queryKey: ["idea-pipeline", idea.id] });
              criticStream.startStream(idea.id, feedback);
            }}
            onSendBack={(target, feedback) => {
              qc.invalidateQueries({ queryKey: ["idea", idea.id] });
              qc.invalidateQueries({ queryKey: ["idea-pipeline", idea.id] });
              qc.invalidateQueries({ queryKey: ["idea-approvals", idea.id] });
              // امسح مخرجات المراحل downstream من ذاكرة الـ stream
              if (target === "intake") {
                stream.reset();
                marketStream.reset();
                businessStream.reset();
                criticStream.reset();
                intakeStream.startStream(idea.id, feedback);
              } else if (target === "evaluation") {
                marketStream.reset();
                businessStream.reset();
                criticStream.reset();
                stream.startStream(idea.id, feedback);
              } else if (target === "market_analysis") {
                businessStream.reset();
                criticStream.reset();
                marketStream.startStream(idea.id, feedback);
              } else if (target === "business_case") {
                criticStream.reset();
                businessStream.startStream(idea.id, feedback);
              }
            }}
          />
        )}

        {/* Rejected state */}
        {idea.current_stage === "rejected" && (
          <div className="bg-red-50 border border-red-200 rounded-2xl p-6 text-center">
            <XCircle className="w-10 h-10 text-red-400 mx-auto mb-2" />
            <p className="text-red-700 font-medium">This idea was not approved for further development.</p>
          </div>
        )}

        {/* Venture ready */}
        {idea.current_stage === "venture_ready" && !showCriticResult && (
          <div className="bg-green-50 border border-green-200 rounded-2xl p-6 text-center">
            <CheckCircle className="w-10 h-10 text-green-500 mx-auto mb-2" />
            <p className="text-green-700 font-medium">
              Critic review approved! Idea is now <strong>Venture Ready</strong>.
            </p>
          </div>
        )}
      </main>
    </div>
  );
}

/**
 * Suspense wrapper مطلوب في Next.js 16 لأن useParams() يُعتبر
 * "dynamic value" لا يمكن prerender إلا ضمن Suspense boundary.
 */
export default function IdeaDetailPage() {
  return (
    <Suspense
      fallback={
        <div className="min-h-screen bg-[#070c17] flex items-center justify-center">
          <Loader2 className="w-6 h-6 animate-spin text-blue-500" />
        </div>
      }
    >
      <IdeaDetailContent />
    </Suspense>
  );
}
