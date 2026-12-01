/**
 * API Client — يتصل بـ FastAPI backend
 *
 * كل الـ requests تمر من هنا:
 * - يُضيف JWT token تلقائياً
 * - يُحوّل HTTP errors إلى exceptions
 * - نقطة مركزية لتغيير الـ base URL
 */

const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";

function getToken(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem("access_token");
}

async function request<T>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const token = getToken();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(options.headers as Record<string, string>),
  };
  if (token) headers["Authorization"] = `Bearer ${token}`;

  const res = await fetch(`${API_BASE}${path}`, { ...options, headers });

  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail ?? "Request failed");
  }
  // 204 No Content
  if (res.status === 204) return undefined as T;
  return res.json();
}

// ── Types ──────────────────────────────────────────────────────

export interface User {
  id: string;
  email: string;
  full_name: string;
  role: "owner" | "reviewer" | "admin";
}

export interface Idea {
  id: string;
  owner_id: string;
  title: string;
  description: string;
  current_stage: string;
  created_at: string;
  updated_at: string;
}

export interface IdeaListResponse {
  items: Idea[];
  total: number;
}

export interface IntakeOutput {
  is_complete: boolean;
  clarifying_questions: string[];
  missing_aspects: string[];
  readiness_notes: string;
  recommendation: "ready" | "needs_clarification";
  still_incomplete?: boolean;
}

export interface CriterionScore {
  score: number;
  reason: string;
}

export interface SimilarIdeaRef {
  id: string;
  title: string;
}

export interface EvaluationOutput {
  score: number;
  summary: string;
  strengths: string[];
  weaknesses: string[];
  recommendation: "proceed" | "reject";
  feasibility?: CriterionScore;
  innovation?: CriterionScore;
  risk?: CriterionScore;
  strategic_fit?: CriterionScore;
  similar_idea_ids?: string[];
  similar_ideas?: SimilarIdeaRef[];
  kb_sources?: string[];
}

export interface CompetitorInfo {
  name: string;
  description: string;
  threat: "low" | "medium" | "high";
}

export interface MarketSource {
  title: string;
  url: string;
  snippet: string;
}

export interface MarketOutput {
  market_size: string;
  top_competitors: CompetitorInfo[];
  opportunity_score: number;  // 1-10
  key_insights: string[];
  recommendation: "invest" | "monitor" | "avoid";
  /** استعلامات البحث التي ولّدها الـ LLM قبل DuckDuckGo */
  search_queries?: string[];
  /** نتائج DuckDuckGo الحقيقية — ليست من هلوسة LLM */
  sources?: MarketSource[];
}

export interface BusinessCostItem {
  name: string;
  amount_eur: number;
  source: "owner" | "market" | "assumption" | string;
  cost_type?: "one_time" | "monthly" | string;
}

export interface BusinessCaseOutput {
  estimated_cost_eur: string;
  estimated_revenue_yr1: string;
  /** null when not reached within 36 months */
  break_even_months: number | null;
  break_even_label?: string;
  key_assumptions: string[];
  risk_factors: string[];
  viability_score: number;
  recommendation: "go" | "hold" | "no_go";
  price_per_month?: number;
  price_source?: string;
  customers_by_month?: number[];
  cost_items?: BusinessCostItem[];
  computed_by?: string;
  finance?: Record<string, unknown>;
  price_conflict?: string | null;
  owner_stated_price_eur?: number | null;
}

export interface SourceRef {
  agent: "owner" | "evaluation" | "market_analysis" | "business_case";
  field: string;
}

export interface Contradiction {
  issue: string;
  a: SourceRef;
  b: SourceRef;
}

export interface CriticOutput {
  overall_risk: "low" | "medium" | "high";
  weaknesses: string[];
  // plain strings in critiques saved before sources were required
  contradictions: (Contradiction | string)[];
  missing_info: string[];
  confidence_in_pipeline: number;
  recommendation: "advance" | "revise" | "kill";
}

export interface RunResponse {
  stage_run_id: string;
  thread_id: string;
  status: "awaiting_approval" | "approved" | "rejected" | "edited" | "completed" | "sent_back";
  intake_result: IntakeOutput | null;
  evaluation: EvaluationOutput | null;
  market_analysis: MarketOutput | null;
  business_case: BusinessCaseOutput | null;
  critique: CriticOutput | null;
  message: string;
  send_back_to?: string | null;
  send_back_feedback?: string | null;
}

// ── Auth ───────────────────────────────────────────────────────

export async function login(email: string, password: string): Promise<string> {
  // OAuth2 form data
  const form = new URLSearchParams();
  form.append("username", email);
  form.append("password", password);

  const res = await fetch(`${API_BASE}/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: form.toString(),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail ?? "Login failed");
  }
  const data = await res.json();
  return data.access_token;
}

export const getMe = (): Promise<User> => request<User>("/auth/me");

// ── Ideas ──────────────────────────────────────────────────────

export const listIdeas = (skip = 0, limit = 20): Promise<IdeaListResponse> =>
  request<IdeaListResponse>(`/ideas?skip=${skip}&limit=${limit}`);

export const getIdea = (id: string): Promise<Idea> =>
  request<Idea>(`/ideas/${id}`);

export const createIdea = (body: { title: string; description: string }): Promise<Idea> =>
  request<Idea>("/ideas", { method: "POST", body: JSON.stringify(body) });

export interface StageCostBreakdown {
  stage: string;
  calls: number;
  tokens_in: number;
  tokens_out: number;
  cost_eur: number;
  latency_ms_total: number;
  providers: string[];
}

export interface LlmCallRow {
  id: string;
  stage: string;
  provider: string;
  model: string;
  status: string;
  latency_ms: number;
  tokens_in: number;
  tokens_out: number;
  cost_eur: number;
  error_message: string | null;
  finish_reason?: string | null;
  is_mock: boolean;
  called_at: string | null;
}

export interface IdeaCostResponse {
  idea_id: string;
  total_calls: number;
  total_tokens_in: number;
  total_tokens_out: number;
  total_cost_eur: number;
  total_latency_ms: number;
  by_stage: StageCostBreakdown[];
  calls: LlmCallRow[];
  /** Cost from pricing table — not a provider invoice */
  cost_is_estimated?: boolean;
}

export const getIdeaCosts = (id: string): Promise<IdeaCostResponse> =>
  request<IdeaCostResponse>(`/ideas/${id}/costs`);

export interface StageSnapshot {
  stage: string;
  status: string;
  run_number: number;
  stage_run_id: string;
  output: Record<string, unknown> | null;
  error_message: string | null;
}

export interface PipelineResponse {
  idea_id: string;
  current_stage: string;
  stages: StageSnapshot[];
  intake_result: IntakeOutput | null;
  evaluation: EvaluationOutput | null;
  market_analysis: MarketOutput | null;
  business_case: BusinessCaseOutput | null;
  critique: CriticOutput | null;
  /** Downstream stages superseded by send-back — re-run when pipeline reaches them */
  stale_stages?: string[];
  awaiting_stage: string | null;
  failed_stage: string | null;
  failed_error: string | null;
  clarification_round?: number;
  still_incomplete?: boolean;
}

export interface OwnerClarificationResponse {
  stage_run_id: string;
  clarification_round: number;
  max_rounds: number;
  should_rerun: boolean;
  message: string;
}

export const submitIntakeClarifications = (
  ideaId: string,
  answers: string[]
): Promise<OwnerClarificationResponse> =>
  request<OwnerClarificationResponse>(`/ideas/${ideaId}/intake-clarifications`, {
    method: "POST",
    body: JSON.stringify({ answers }),
  });

export const getIdeaPipeline = (id: string): Promise<PipelineResponse> =>
  request<PipelineResponse>(`/ideas/${id}/pipeline`);

export interface ApprovalHistoryItem {
  id: string;
  stage: string;
  run_number: number;
  decision: string;
  comment: string | null;
  edit_payload: Record<string, unknown> | null;
  decided_by_email: string | null;
  decided_by_name: string | null;
  decided_at: string;
}

export interface ApprovalHistoryResponse {
  idea_id: string;
  approvals: ApprovalHistoryItem[];
}

export const getIdeaApprovals = (id: string): Promise<ApprovalHistoryResponse> =>
  request<ApprovalHistoryResponse>(`/ideas/${id}/approvals`);

// ── Agent Runs ─────────────────────────────────────────────────

export const startEvaluation = (ideaId: string): Promise<RunResponse> =>
  request<RunResponse>(`/ideas/${ideaId}/evaluate`, { method: "POST" });

export const submitDecision = (
  ideaId: string,
  decision: "approved" | "rejected" | "edited",
  comment = ""
): Promise<RunResponse> =>
  request<RunResponse>(`/ideas/${ideaId}/decide`, {
    method: "POST",
    body: JSON.stringify({ decision, comment }),
  });

export const submitIntakeDecision = (
  ideaId: string,
  decision: "approved" | "rejected" | "edited",
  comment = ""
): Promise<RunResponse> =>
  request<RunResponse>(`/ideas/${ideaId}/intake-decide`, {
    method: "POST",
    body: JSON.stringify({ decision, comment }),
  });

export const MAX_CLARIFICATION_ROUNDS = 2;

export const submitMarketDecision = (
  ideaId: string,
  decision: "approved" | "rejected" | "edited",
  comment = ""
): Promise<RunResponse> =>
  request<RunResponse>(`/ideas/${ideaId}/market-decide`, {
    method: "POST",
    body: JSON.stringify({ decision, comment }),
  });

export const submitBusinessDecision = (
  ideaId: string,
  decision: "approved" | "rejected" | "edited",
  comment = ""
): Promise<RunResponse> =>
  request<RunResponse>(`/ideas/${ideaId}/business-decide`, {
    method: "POST",
    body: JSON.stringify({ decision, comment }),
  });

export type CriticDecision = "approved" | "rejected" | "edited" | "send_back";

export const SEND_BACK_TARGETS = [
  "business_case",
  "market_analysis",
  "evaluation",
  "intake",
] as const;

export type SendBackTarget = (typeof SEND_BACK_TARGETS)[number];

export const submitCriticDecision = (
  ideaId: string,
  decision: CriticDecision,
  comment = "",
  sendBackTo?: SendBackTarget | null
): Promise<RunResponse> =>
  request<RunResponse>(`/ideas/${ideaId}/critic-decide`, {
    method: "POST",
    body: JSON.stringify({
      decision,
      comment,
      ...(decision === "send_back" && sendBackTo
        ? { send_back_to: sendBackTo }
        : {}),
    }),
  });
