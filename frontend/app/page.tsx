"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowRight,
  Code2,
  Shield,
  CheckCircle2,
  Lock,
  Cpu,
  Layers,
  Activity,
  ChevronRight,
  Lightbulb,
} from "lucide-react";
import { getDemoStatus } from "@/lib/api";

const FALLBACK_VIDEO =
  "https://portfolio-xi-opal-35.vercel.app/videos/idea-to-venture-demo.mp4";
const FALLBACK_PORTFOLIO = "https://portfolio-xi-opal-35.vercel.app";
const FALLBACK_GITHUB =
  "https://github.com/ahmad-alhalwany/idea-to-venture-agents";
const FALLBACK_GUARDRAIL =
  "https://github.com/ahmad-alhalwany/eu-guardrail-slm";

const PIPELINE_STAGES = [
  {
    step: "01",
    name: "Intake",
    desc: "Completeness check & up to 2 clarifying rounds",
    checkpoint: "user_input",
  },
  {
    step: "02",
    name: "Evaluation",
    desc: "Rubric scores + pgvector KB & similar-idea RAG",
    checkpoint: null,
  },
  {
    step: "03",
    name: "Market",
    desc: "Live web search with per-paragraph snippet screening",
    checkpoint: "web_snippet",
  },
  {
    step: "04",
    name: "Business Case",
    desc: "LLM assumptions computed deterministically in Python",
    checkpoint: null,
  },
  {
    step: "05",
    name: "Critic",
    desc: "Adversarial contradiction check + send-back / override",
    checkpoint: "reviewer_comment",
  },
];

const PILLARS = [
  {
    icon: CheckCircle2,
    title: "Human approval gates",
    body: "LangGraph interrupt() + PostgresSaver pause between every stage for Approve, Request Edit, Send Back, or Reject.",
  },
  {
    icon: Lock,
    title: "Permissions & audit chain",
    body: "PostgreSQL Row-Level Security (app_user NOBYPASSRLS), Separation of Duties, and tamper-evident SHA-256 audit log.",
  },
  {
    icon: Shield,
    title: "ONNX INT8 guardrail",
    body: "Binary SAFE/UNSAFE classifier (v2_xlmr_base, tau=0.97196) hosted on a separate HF Space, fail-closed, per-paragraph web screening.",
  },
  {
    icon: Activity,
    title: "Low-cost ops & evals",
    body: "Groq → OpenRouter → Cloudflare → Gemini fallback chain, per-call token/€ tracking, Langfuse traces, and pytest regression evals.",
  },
];

export default function LandingPage() {
  const { data: demo } = useQuery({
    queryKey: ["demo-status"],
    queryFn: getDemoStatus,
    staleTime: 60_000,
    retry: 1,
  });

  const videoUrl = demo?.video_url || FALLBACK_VIDEO;
  const portfolio = demo?.portfolio_url || FALLBACK_PORTFOLIO;
  const github = demo?.github_url || FALLBACK_GITHUB;
  const guardrailRepo = demo?.guardrail_repo_url || FALLBACK_GUARDRAIL;

  return (
    <div className="min-h-screen bg-[#070c17] text-slate-100 relative overflow-x-hidden">
      {/* Ambient backdrop */}
      <div className="pointer-events-none fixed inset-0 bg-hero-grid opacity-70" />
      <div className="pointer-events-none fixed inset-0 bg-[radial-gradient(ellipse_75%_50%_at_50%_-10%,rgba(56,189,248,0.22),transparent_65%),radial-gradient(ellipse_45%_35%_at_90%_85%,rgba(16,185,129,0.14),transparent_60%)]" />

      {/* Header */}
      <header className="relative z-10 border-b border-slate-800/70 bg-[#070c17]/75 backdrop-blur-md sticky top-0">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-3 px-4 py-3.5">
          <Link href="/" className="flex items-center gap-2.5">
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-cyan-400 to-emerald-400 text-slate-950 shadow-sm shadow-cyan-500/20">
              <Lightbulb className="h-4 w-4" />
            </span>
            <span className="text-sm font-semibold tracking-tight text-white">
              Idea-to-Venture
            </span>
          </Link>
          <nav className="flex flex-wrap items-center gap-2 sm:gap-4 text-xs text-slate-300">
            <Link href="/examples" className="rounded-md px-2 py-1 hover:bg-slate-800/70 hover:text-white transition-colors">
              Examples
            </Link>
            <Link href="/ideas/new" className="rounded-md px-2 py-1 text-cyan-300 hover:bg-cyan-500/10 hover:text-cyan-200 transition-colors">
              Try live
            </Link>
            <Link href="/login" className="rounded-md px-2 py-1 hover:bg-slate-800/70 hover:text-white transition-colors">
              Sign in
            </Link>
            <a
              href={github}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 rounded-md border border-slate-700/80 px-2.5 py-1 text-slate-200 hover:border-slate-500 hover:text-white transition-colors"
            >
              <Code2 className="h-3.5 w-3.5" /> GitHub
            </a>
          </nav>
        </div>
      </header>

      <main className="relative z-10 mx-auto max-w-5xl px-4 pb-24 pt-10 sm:pt-14">
        {/* Status pill */}
        <div className="inline-flex flex-wrap items-center gap-2 rounded-full border border-cyan-500/30 bg-cyan-500/10 px-3 py-1 text-xs font-medium text-cyan-200">
          <span className="h-1.5 w-1.5 rounded-full bg-emerald-400 animate-pulse" />
          5-Agent HITL Pipeline · PostgreSQL RLS · ONNX INT8 Guardrail
        </div>

        {/* Hero */}
        <h1 className="mt-5 max-w-3xl text-3xl font-semibold leading-[1.12] tracking-tight text-white sm:text-5xl">
          Idea-to-Venture{" "}
          <span className="bg-gradient-to-r from-cyan-300 via-sky-200 to-emerald-300 bg-clip-text text-transparent">
            Agent Pipeline
          </span>
        </h1>
        <p className="mt-4 max-w-2xl text-sm leading-relaxed text-slate-300 sm:text-base">
          A production-style multi-agent system that takes an employee idea through
          Intake → Evaluation → Market Analysis → Business Case → Critic with a
          mandatory human approval gate between every stage — built to demonstrate
          row-level permissions, deterministic Python finance, structured evals, and
          prompt-injection screening on free-tier LLM providers.
        </p>

        {/* Primary actions */}
        <div className="mt-7 flex flex-wrap items-center gap-3">
          <Link
            href="/ideas/new"
            className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-cyan-400 to-emerald-400 px-5 py-2.5 text-sm font-semibold text-slate-950 shadow-lg shadow-cyan-500/20 hover:brightness-105 transition"
          >
            Try live / test injection <ArrowRight className="h-4 w-4" />
          </Link>
          <Link
            href="/examples"
            className="inline-flex items-center gap-2 rounded-xl border border-slate-700 bg-slate-900/70 px-5 py-2.5 text-sm font-medium text-slate-100 hover:border-slate-500 hover:bg-slate-800/70 transition"
          >
            Browse sample runs
          </Link>
          <a
            href={github}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-2 rounded-xl border border-slate-700/80 px-4 py-2.5 text-sm text-slate-300 hover:border-slate-500 hover:text-white transition"
          >
            <Code2 className="h-4 w-4" /> GitHub
          </a>
          <span className="inline-flex items-center rounded-xl border border-slate-800 bg-slate-900/60 px-3.5 py-2.5 text-xs text-slate-400">
            Paper: in preparation
          </span>
        </div>

        {demo?.examples_only && (
          <div className="mt-5 rounded-xl border border-amber-500/35 bg-amber-500/10 px-4 py-3 text-sm text-amber-100">
            {demo.message}
          </div>
        )}

        {/* 4 Engineering Pillars */}
        <section className="mt-12 grid grid-cols-1 gap-3.5 sm:grid-cols-2 lg:grid-cols-4">
          {PILLARS.map((p) => {
            const Icon = p.icon;
            return (
              <div
                key={p.title}
                className="rounded-2xl border border-slate-800/90 bg-slate-900/55 p-4 backdrop-blur-sm hover:border-slate-700 transition-colors"
              >
                <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-cyan-500/10 text-cyan-300 border border-cyan-500/20">
                  <Icon className="h-4 w-4" />
                </div>
                <h2 className="mt-3 text-sm font-semibold text-white">{p.title}</h2>
                <p className="mt-1.5 text-xs leading-relaxed text-slate-400">{p.body}</p>
              </div>
            );
          })}
        </section>

        {/* Visual 5-Stage Pipeline */}
        <section className="mt-12">
          <div className="flex flex-wrap items-end justify-between gap-2">
            <div>
              <p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-cyan-400/90">
                Workflow
              </p>
              <h2 className="mt-1 text-lg font-semibold text-white">
                Five agents, human gates between every stage
              </h2>
            </div>
            <span className="text-xs text-slate-400 font-mono">
              LangGraph · PostgresSaver · SSE streaming
            </span>
          </div>

          <div className="mt-4 grid grid-cols-1 gap-2.5 md:grid-cols-5">
            {PIPELINE_STAGES.map((s, idx) => (
              <div
                key={s.step}
                className="relative rounded-xl border border-slate-800 bg-slate-900/60 p-3.5 flex flex-col justify-between"
              >
                <div>
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-[11px] text-cyan-400">{s.step}</span>
                    {idx < PIPELINE_STAGES.length - 1 && (
                      <ChevronRight className="hidden md:inline h-3.5 w-3.5 text-slate-600" />
                    )}
                  </div>
                  <p className="mt-1.5 text-sm font-semibold text-white">{s.name}</p>
                  <p className="mt-1 text-xs leading-relaxed text-slate-400">{s.desc}</p>
                </div>
                {s.checkpoint && (
                  <span className="mt-3 inline-flex w-fit items-center gap-1 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 font-mono text-[10px] text-emerald-300">
                    <Shield className="h-2.5 w-2.5" /> {s.checkpoint}
                  </span>
                )}
              </div>
            ))}
          </div>
        </section>

        {/* Video showcase */}
        <section className="mt-12 overflow-hidden rounded-2xl border border-slate-800 bg-slate-900/60 shadow-2xl shadow-cyan-950/40">
          <div className="flex items-center justify-between border-b border-slate-800/90 bg-slate-950/70 px-4 py-2.5">
            <div className="flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-full bg-slate-700" />
              <span className="h-2.5 w-2.5 rounded-full bg-slate-700" />
              <span className="h-2.5 w-2.5 rounded-full bg-slate-700" />
            </div>
            <span className="font-mono text-[11px] text-slate-400">
              End-to-end walkthrough (2 min)
            </span>
            <span className="w-10" />
          </div>
          <video
            className="aspect-video w-full bg-black"
            controls
            playsInline
            preload="metadata"
            src={videoUrl}
          >
            Your browser does not support the video tag.
          </video>
        </section>

        {/* Architecture compact spec */}
        <section className="mt-12 rounded-2xl border border-slate-800/90 bg-slate-900/50 p-5">
          <div className="flex items-center gap-2">
            <Layers className="h-4 w-4 text-cyan-400" />
            <h2 className="text-sm font-semibold text-white">Runtime Architecture</h2>
          </div>
          <p className="mt-1 text-xs text-slate-400">
            FastAPI · LangGraph HITL · PostgreSQL RLS + audit hash chain · Redis caps ·
            Remote ONNX INT8 guardrail
          </p>
          <pre className="mt-3.5 overflow-x-auto rounded-xl border border-slate-800 bg-slate-950/90 p-4 font-mono text-[11px] leading-5 text-slate-300">
{`Browser (Next.js + SSE) → FastAPI + LangGraph (interrupt per stage)
                             ├── LLM fallback: Groq → OpenRouter → Cloudflare → Gemini
                             ├── Postgres: RLS (app_user NOBYPASSRLS) + SHA-256 audit chain
                             ├── Redis: guest & global daily caps (2 runs/day)
                             └── Guardrail /screen (remote HF Space, ONNX INT8 v2_xlmr_base)
                                 per-paragraph web_snippet screening · tau=0.97196 · fail-closed`}
          </pre>
        </section>

        {/* Research & Honest Limits + Privacy side-by-side */}
        <div className="mt-8 grid grid-cols-1 gap-4 md:grid-cols-2">
          <section className="rounded-2xl border border-slate-800/90 bg-slate-900/50 p-5">
            <div className="flex items-start gap-3">
              <Shield className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
              <div className="text-xs sm:text-sm text-slate-300 space-y-2">
                <p className="font-semibold text-white">Research &amp; honest limits</p>
                <p className="leading-relaxed">
                  What runs live is a binary SAFE/UNSAFE prompt-injection classifier
                  (ONNX INT8, <span className="font-mono text-slate-200">v2_xlmr_base</span>,{" "}
                  <span className="font-mono text-slate-200">tau_fpr5 = 0.97196</span>),
                  screening <span className="font-mono">user_input</span>,{" "}
                  <span className="font-mono">web_snippet</span> (per-paragraph to eliminate
                  cross-paragraph false positives on German/Arabic pages), and{" "}
                  <span className="font-mono">reviewer_comment</span>.
                </p>
                <p className="rounded-lg border border-amber-500/25 bg-amber-500/10 px-3 py-2 text-xs leading-relaxed text-amber-200/95">
                  <strong>Known limits:</strong> Strong on classic override injections, but
                  mostly misses task-aligned instructions and false claims (e.g. fabricated
                  competitor claims). Does not detect PII or assign sub-categories.
                  Search-snippet URLs are marked <span className="font-mono">unverified</span>.
                </p>
                <p className="text-xs leading-relaxed text-slate-400">
                  <a
                    href={guardrailRepo}
                    target="_blank"
                    rel="noreferrer"
                    className="text-cyan-300 underline-offset-2 hover:underline"
                  >
                    eu-guardrail-slm
                  </a>
                  {" · "}
                  <a
                    href="https://huggingface.co/ahmadahmad123a123a/eu-guardrail-slm-onnx"
                    target="_blank"
                    rel="noreferrer"
                    className="text-cyan-300 underline-offset-2 hover:underline"
                  >
                    Hugging Face ONNX repo
                  </a>
                  {" · "}
                  <span>Paper: in preparation</span>
                </p>
                {demo?.guardrail_status === "warming_up" && (
                  <p className="text-xs text-amber-300">{demo.guardrail_message}</p>
                )}
              </div>
            </div>
          </section>

          <section className="rounded-2xl border border-slate-800/90 bg-slate-900/50 p-5">
            <div className="flex items-start gap-3">
              <Cpu className="mt-0.5 h-4 w-4 shrink-0 text-cyan-400" />
              <div className="text-xs sm:text-sm text-slate-300 space-y-2">
                <p className="font-semibold text-white">Privacy &amp; data retention</p>
                <p className="leading-relaxed">
                  If you submit your own idea, the text is sent to third-party LLM
                  providers (Groq, OpenRouter, Cloudflare, or Gemini) and screened by
                  our guardrail service hosted on Hugging Face Spaces. Cloudflare
                  Turnstile processes your IP address for bot protection. Do not enter
                  personal or confidential data. Guest accounts expire after 7 days and
                  are purged by a background job running every 6 hours — deleting ideas,
                  stage runs, LLM logs, and LangGraph checkpoints.
                </p>
                <p className="leading-relaxed text-slate-400 text-xs">
                  Guardrail events (<span className="font-mono">guardrail_events</span>)
                  store only an HMAC-SHA256 hash, heuristic language tag, score, tau,
                  model variant, verdict, and latency — never the raw text. Sample runs
                  are pre-computed and make no external LLM calls. Details:{" "}
                  <Link href="/datenschutz" className="text-cyan-300 underline-offset-2 hover:underline">
                    Datenschutzerklärung
                  </Link>
                  .
                </p>
              </div>
            </div>
          </section>
        </div>

        {/* Footer */}
        <footer className="mt-14 flex flex-wrap items-center justify-between gap-4 border-t border-slate-800/80 pt-6 text-xs text-slate-500">
          <span>Idea-to-Venture Agent Pipeline</span>
          <div className="flex flex-wrap gap-4">
            <Link href="/impressum" className="hover:text-slate-300 transition-colors">
              Impressum
            </Link>
            <Link href="/datenschutz" className="hover:text-slate-300 transition-colors">
              Datenschutz
            </Link>
            <a href={portfolio} className="hover:text-slate-300 transition-colors">
              Portfolio
            </a>
            <a href={guardrailRepo} className="hover:text-slate-300 transition-colors">
              eu-guardrail-slm
            </a>
          </div>
        </footer>
      </main>
    </div>
  );
}
