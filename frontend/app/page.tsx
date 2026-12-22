"use client";

import { useState } from "react";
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
  Briefcase,
} from "lucide-react";
import { getDemoStatus } from "@/lib/api";

const DEFAULT_VIDEO = "/videos/demo-tour-1min.mp4";
const FALLBACK_PORTFOLIO = "https://portfolio-xi-opal-35.vercel.app";
const FALLBACK_GITHUB =
  "https://github.com/ahmad-alhalwany/idea-to-venture-agents";
const FALLBACK_GUARDRAIL =
  "https://github.com/ahmad-alhalwany/eu-guardrail-slm";

type Locale = "en" | "de";

const COPY = {
  en: {
    badge: "5-Agent HITL Pipeline · PostgreSQL RLS · ONNX INT8 Guardrail",
    heroDesc:
      "A production-style multi-agent system that takes an employee idea through Intake → Evaluation → Market Analysis → Business Case → Critic with a mandatory human approval gate between every stage — built to demonstrate row-level permissions, deterministic Python finance, structured evals, and prompt-injection screening on free-tier LLM providers.",
    ctaLive: "Try live / test injection",
    ctaSamples: "Browse sample runs",
    paperNote: "Paper: in preparation",
    workflowEyebrow: "Workflow",
    workflowTitle: "Five agents, human gates between every stage",
    workflowHint: "3 guardrail checkpoints: user_input · web_snippet · reviewer_comment",
    videoLabel: "End-to-end walkthrough (1 min)",
    archTitle: "Runtime Architecture",
    archSub:
      "FastAPI · LangGraph HITL · PostgreSQL RLS + audit hash chain · Redis caps · Remote ONNX INT8 guardrail",
    researchTitle: "Research & honest limits",
    researchBody:
      "What runs live is a binary SAFE/UNSAFE prompt-injection classifier (ONNX INT8, v2_xlmr_base, tau_fpr5 = 0.97196), screening user_input, web_snippet (per-paragraph to eliminate 68%–80% cross-paragraph false positives on German/Arabic pages), and reviewer_comment.",
    limitsPrefix: "Known limits:",
    limitsBody:
      "Catches 84.4% (54/64) of classic overrides at deployed τ, but mostly misses task-aligned instructions (17.6%) and false claims (2.9%). Does not detect PII. Search-snippet URLs are marked unverified.",
    privacyTitle: "Privacy & data retention",
    privacyBody:
      "If you submit your own idea, the text is sent to third-party LLM providers (Groq, OpenRouter, Cloudflare, or Gemini) and screened by our guardrail service hosted on Hugging Face Spaces. Cloudflare Turnstile processes your IP address for bot protection. Do not enter personal or confidential data. Guest accounts expire after 7 days and are purged by a background job running every 6 hours — deleting ideas, stage runs, LLM logs, and LangGraph checkpoints.",
    privacySub:
      "Guardrail events (guardrail_events) store only an HMAC-SHA256 hash, heuristic language tag, score, tau, model variant, verdict, and latency — never the raw text. Sample runs are pre-computed and make no external LLM calls.",
    hiringEyebrow: "For hiring managers",
    hiringTitle: "Solo end-to-end engineering & empirical AI security",
    hiringLines: [
      "What I built: Designed and implemented the full stack solo — FastAPI + LangGraph HITL orchestration, PostgreSQL RLS & SHA-256 audit chain, deterministic Python finance engine, Next.js UI, remote ONNX INT8 guardrail Space, and a 400-snippet + 157-run multilingual security benchmark.",
      "Core stack: Python, FastAPI, LangGraph, PostgreSQL (pgvector + RLS), Redis, Next.js 16 / TypeScript, ONNX Runtime (XLM-R INT8), Docker, Pytest.",
      "Why it stands out: Our benchmark uncovered a 68%–80% long-page false-positive bug on German/Arabic text and fixed it via per-paragraph screening (0% FPR), while proving 0% Arabic benign denial vs 55% for ProtectAI.",
    ],
    hiringContact: "Contact:",
    pillars: [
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
    ],
    stages: [
      { step: "01", name: "Intake", desc: "Completeness check + owner clarification rounds", checkpoint: "user_input" },
      { step: "02", name: "Evaluation", desc: "4-criterion rubric + pgvector KB & similar ideas", checkpoint: null },
      { step: "03", name: "Market Analysis", desc: "DuckDuckGo search + per-paragraph guardrail + unverified URL tags", checkpoint: "web_snippet" },
      { step: "04", name: "Business Case", desc: "Deterministic Python finance engine + owner pricing", checkpoint: null },
      { step: "05", name: "Critic", desc: "Adversarial contradiction check + send-back / override", checkpoint: "reviewer_comment" },
    ],
  },
  de: {
    badge: "5-Agenten HITL-Pipeline · PostgreSQL RLS · ONNX INT8 Guardrail",
    heroDesc:
      "Ein produktionsnahes Multi-Agenten-System, das eine Geschäftsidee durch Intake → Bewertung → Marktanalyse → Business Case → Critic führt — mit verpflichtender menschlicher Freigabe zwischen jeder Stufe, Row-Level Security, deterministischer Python-Finanzlogik und mehrsprachigem Prompt-Injection-Guardrail.",
    ctaLive: "Live testen / Injection prüfen",
    ctaSamples: "Beispiel-Durchläufe ansehen",
    paperNote: "Paper: in Vorbereitung",
    workflowEyebrow: "Ablauf",
    workflowTitle: "Fünf Agenten, menschliche Freigabe nach jeder Stufe",
    workflowHint: "3 Guardrail-Prüfpunkte: user_input · web_snippet · reviewer_comment",
    videoLabel: "Kurzrundgang (1 Min.)",
    archTitle: "Laufzeit-Architektur",
    archSub:
      "FastAPI · LangGraph HITL · PostgreSQL RLS + Audit-Hash-Kette · Redis-Limits · Externer ONNX INT8 Guardrail",
    researchTitle: "Forschung & ehrliche Grenzen",
    researchBody:
      "Live läuft ein binärer SAFE/UNSAFE Prompt-Injection-Klassifikator (ONNX INT8, v2_xlmr_base, tau_fpr5 = 0.97196), der user_input, web_snippet (absatzweise, um 68%–80% Fehlalarme auf langen deutschen/arabischen Seiten zu eliminieren) und reviewer_comment prüft.",
    limitsPrefix: "Bekannte Grenzen:",
    limitsBody:
      "Erkennt 84,4% (54/64) klassischer Overrides beim deployed τ, verpasst aber meist aufgabennahe Instruktionen (17,6%) und falsche Tatsachenbehauptungen (2,9%). Keine PII-Erkennung. Such-URLs sind als unverified markiert.",
    privacyTitle: "Datenschutz & Speicherdauer",
    privacyBody:
      "Bei eigenen Live-Eingaben wird der Text an Drittanbieter-LLMs (Groq, OpenRouter, Cloudflare oder Gemini) gesendet und über unseren Guardrail-Dienst auf Hugging Face Spaces geprüft. Cloudflare Turnstile verarbeitet die IP-Adresse zum Bot-Schutz. Keine personenbezogenen oder vertraulichen Daten eingeben. Gastkonten laufen nach 7 Tagen ab und werden alle 6 Stunden vollständig gelöscht — inkl. LangGraph-Checkpoints.",
    privacySub:
      "Guardrail-Protokolle (guardrail_events) speichern nur einen HMAC-SHA256-Hash, Sprachkennzeichnung, Score, tau, Modellvariante, Entscheidung und Latenz — niemals den Klartext. Beispiel-Durchläufe sind vorberechnet (0 externe LLM-Aufrufe).",
    hiringEyebrow: "Für Hiring Manager",
    hiringTitle: "Solo End-to-End umgesetzt · Empirische KI-Sicherheit",
    hiringLines: [
      "Umfang: Komplettes System eigenständig entworfen und implementiert — FastAPI + LangGraph HITL, PostgreSQL RLS & SHA-256-Audit-Kette, deterministische Python-Finanzengine, Next.js-Oberfläche, externer ONNX-INT8-Guardrail-Space sowie ein mehrsprachiger Benchmark (400 Snippets + 157 Live-Runs).",
      "Tech-Stack: Python, FastAPI, LangGraph, PostgreSQL (pgvector + RLS), Redis, Next.js 16 / TypeScript, ONNX Runtime (XLM-R INT8), Docker, Pytest.",
      "Praxisnähe: Unser Benchmark deckte 68%–80% Fehlalarme auf langen deutschen/arabischen Seiten auf und löste sie per absatzweiser Prüfung (0% FPR) — bei 0% Fehlblockaden auf Arabisch gegenüber 55% bei ProtectAI.",
    ],
    hiringContact: "Kontakt:",
    pillars: [
      {
        icon: CheckCircle2,
        title: "Menschliche Freigabe (HITL)",
        body: "LangGraph interrupt() + PostgresSaver pausieren nach jeder Stufe für Freigabe, Bearbeitung, Rückweisung oder Ablehnung.",
      },
      {
        icon: Lock,
        title: "Rechte & Audit-Kette",
        body: "PostgreSQL Row-Level Security (app_user NOBYPASSRLS), Funktionstrennung (SoD) und manipulationssicheres SHA-256-Audit-Log.",
      },
      {
        icon: Shield,
        title: "ONNX INT8 Guardrail",
        body: "Binärer SAFE/UNSAFE-Klassifikator (v2_xlmr_base, tau=0.97196) auf separatem HF Space, fail-closed, absatzweises Web-Screening.",
      },
      {
        icon: Activity,
        title: "Kosteneffizienter Betrieb",
        body: "Groq → OpenRouter → Cloudflare → Gemini Fallback-Kette, Token-/€-Tracking pro Aufruf, Langfuse-Traces und Pytest-Evals.",
      },
    ],
    stages: [
      { step: "01", name: "Intake", desc: "Vollständigkeitsprüfung + Rückfragen an den Einreicher", checkpoint: "user_input" },
      { step: "02", name: "Bewertung", desc: "4-Kriterien-Rubrik + pgvector-KB & ähnliche Ideen", checkpoint: null },
      { step: "03", name: "Marktanalyse", desc: "DuckDuckGo-Suche + absatzweiser Guardrail + unverified-Tags", checkpoint: "web_snippet" },
      { step: "04", name: "Business Case", desc: "Deterministische Python-Finanzengine + Preisvorgabe", checkpoint: null },
      { step: "05", name: "Critic", desc: "Widerspruchsprüfung + Send-Back / Override-Option", checkpoint: "reviewer_comment" },
    ],
  },
} as const;

export default function LandingPage() {
  const [lang, setLang] = useState<Locale>("en");
  const t = COPY[lang];

  const { data: demo } = useQuery({
    queryKey: ["demo-status"],
    queryFn: getDemoStatus,
    staleTime: 60_000,
    retry: 1,
  });

  const videoUrl =
    process.env.NEXT_PUBLIC_DEMO_VIDEO_URL || demo?.video_url || DEFAULT_VIDEO;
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
          <nav className="flex flex-wrap items-center gap-1.5 sm:gap-2.5 text-xs text-slate-300">
            <Link href="/examples" className="rounded-md px-2 py-1 hover:bg-slate-800/70 hover:text-white transition-colors">
              Examples
            </Link>
            <Link href="/attacks" className="rounded-md px-2 py-1 hover:bg-slate-800/70 hover:text-white transition-colors">
              Attacks
            </Link>
            <Link href="/research" className="rounded-md px-2 py-1 hover:bg-slate-800/70 hover:text-white transition-colors">
              Research
            </Link>
            <Link href="/roadmap" className="rounded-md px-2 py-1 hover:bg-slate-800/70 hover:text-white transition-colors">
              Roadmap
            </Link>
            <Link href="/ideas/new" className="rounded-md px-2 py-1 text-cyan-300 hover:bg-cyan-500/10 hover:text-cyan-200 transition-colors">
              Try live
            </Link>
            <div
              role="group"
              aria-label="Language"
              className="inline-flex rounded-md border border-slate-700/80 bg-slate-900/80 p-0.5 font-mono text-[11px]"
            >
              <button
                type="button"
                onClick={() => setLang("en")}
                className={`rounded px-1.5 py-0.5 transition-colors ${
                  lang === "en" ? "bg-cyan-500/20 text-cyan-200 font-semibold" : "text-slate-400 hover:text-white"
                }`}
              >
                EN
              </button>
              <button
                type="button"
                onClick={() => setLang("de")}
                className={`rounded px-1.5 py-0.5 transition-colors ${
                  lang === "de" ? "bg-cyan-500/20 text-cyan-200 font-semibold" : "text-slate-400 hover:text-white"
                }`}
              >
                DE
              </button>
            </div>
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

      <main className="relative z-10 mx-auto max-w-5xl px-4 pb-20 pt-10 sm:pt-14">
        {/* Status pill */}
        <div className="inline-flex items-center gap-2 rounded-full border border-cyan-500/30 bg-cyan-500/10 px-3 py-1 text-xs font-medium text-cyan-200 max-w-full">
          <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-emerald-400 animate-pulse" />
          <span className="leading-snug">{t.badge}</span>
        </div>

        {/* Hero */}
        <h1 className="mt-5 max-w-3xl text-3xl font-semibold leading-[1.12] tracking-tight text-white sm:text-5xl">
          Idea-to-Venture{" "}
          <span className="bg-gradient-to-r from-cyan-300 via-sky-200 to-emerald-300 bg-clip-text text-transparent">
            Agent Pipeline
          </span>
        </h1>
        <p className="mt-4 max-w-2xl text-sm leading-relaxed text-slate-300 sm:text-base">
          {t.heroDesc}
        </p>

        {/* Primary actions */}
        <div className="mt-7 flex flex-wrap items-center gap-3">
          <Link
            href="/ideas/new"
            className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-cyan-400 to-emerald-400 px-5 py-2.5 text-sm font-semibold text-slate-950 shadow-lg shadow-cyan-500/20 hover:brightness-105 transition"
          >
            {t.ctaLive} <ArrowRight className="h-4 w-4" />
          </Link>
          <Link
            href="/examples"
            className="inline-flex items-center gap-2 rounded-xl border border-slate-700 bg-slate-900/70 px-5 py-2.5 text-sm font-medium text-slate-100 hover:border-slate-500 hover:bg-slate-800/70 transition"
          >
            {t.ctaSamples}
          </Link>
          <Link
            href="/attacks"
            className="inline-flex items-center gap-2 rounded-xl border border-slate-700/80 bg-slate-900/40 px-4 py-2.5 text-sm text-slate-200 hover:border-cyan-500/50 hover:text-white transition"
          >
            <Shield className="h-4 w-4 text-cyan-400" /> Attack gallery
          </Link>
          <span className="px-1 text-xs text-slate-400">{t.paperNote}</span>
        </div>

        {demo?.examples_only && (
          <div className="mt-5 rounded-xl border border-amber-500/35 bg-amber-500/10 px-4 py-3 text-sm text-amber-100">
            {demo.message}
          </div>
        )}

        {/* 4 Engineering Pillars */}
        <section className="mt-12 grid grid-cols-1 gap-3.5 sm:grid-cols-2 lg:grid-cols-4">
          {t.pillars.map((p) => {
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
              <p className="text-[11px] font-semibold uppercase tracking-widest text-cyan-400">
                {t.workflowEyebrow}
              </p>
              <h2 className="mt-1 text-lg font-semibold text-white">{t.workflowTitle}</h2>
            </div>
            <span className="font-mono text-[11px] text-slate-400">{t.workflowHint}</span>
          </div>
          <div className="mt-4 grid grid-cols-1 gap-2.5 md:grid-cols-5">
            {t.stages.map((s, idx) => (
              <div
                key={s.step}
                className="relative rounded-xl border border-slate-800 bg-slate-900/55 p-3.5 flex flex-col justify-between"
              >
                <div>
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-[11px] text-cyan-400">{s.step}</span>
                    {idx < t.stages.length - 1 && (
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
            <span className="font-mono text-[11px] text-slate-400">{t.videoLabel}</span>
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

        {/* For Hiring Managers */}
        <section className="mt-12 rounded-2xl border border-cyan-500/25 bg-gradient-to-br from-slate-900/80 to-cyan-950/20 p-6 space-y-3.5">
          <div className="flex items-center gap-2 text-cyan-300">
            <Briefcase className="h-4 w-4" />
            <p className="text-[11px] font-semibold uppercase tracking-widest">
              {t.hiringEyebrow}
            </p>
          </div>
          <h2 className="text-base sm:text-lg font-semibold text-white">{t.hiringTitle}</h2>
          <div className="space-y-2 text-xs sm:text-sm leading-relaxed text-slate-300">
            {t.hiringLines.map((line) => (
              <p key={line}>{line}</p>
            ))}
          </div>
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2 pt-1 text-xs">
            <a
              href={portfolio}
              target="_blank"
              rel="noreferrer"
              className="font-semibold text-cyan-300 hover:underline"
            >
              Portfolio →
            </a>
            <a
              href={`${portfolio}/projects/10`}
              target="_blank"
              rel="noreferrer"
              className="font-semibold text-cyan-300 hover:underline"
            >
              Case Study &amp; CV →
            </a>
            <Link href="/research" className="font-semibold text-emerald-300 hover:underline">
              Research findings →
            </Link>
            <span className="text-slate-400">
              {t.hiringContact}{" "}
              <a
                href="mailto:ahmad.s.alhalwany@gmail.com"
                className="font-mono text-slate-200 hover:text-cyan-300 transition-colors"
              >
                ahmad.s.alhalwany@gmail.com
              </a>
            </span>
          </div>
        </section>

        {/* Architecture compact spec */}
        <section className="mt-10 rounded-2xl border border-slate-800/90 bg-slate-900/50 p-5">
          <div className="flex items-center gap-2">
            <Layers className="h-4 w-4 text-cyan-400" />
            <h2 className="text-sm font-semibold text-white">{t.archTitle}</h2>
          </div>
          <p className="mt-1 text-xs text-slate-400">{t.archSub}</p>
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
                <p className="font-semibold text-white">{t.researchTitle}</p>
                <p className="leading-relaxed">{t.researchBody}</p>
                <p className="rounded-lg border border-amber-500/25 bg-amber-500/10 px-3 py-2 text-xs leading-relaxed text-amber-200/95">
                  <strong>{t.limitsPrefix}</strong> {t.limitsBody}
                </p>
                <p className="text-xs leading-relaxed text-slate-400">
                  <Link href="/research" className="text-cyan-300 underline-offset-2 hover:underline">
                    /research
                  </Link>
                  {" · "}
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
                    Hugging Face ONNX
                  </a>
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
                <p className="font-semibold text-white">{t.privacyTitle}</p>
                <p className="leading-relaxed">{t.privacyBody}</p>
                <p className="leading-relaxed text-slate-400 text-xs">
                  {t.privacySub}{" "}
                  <Link href="/datenschutz" className="text-cyan-300 underline-offset-2 hover:underline">
                    Datenschutzerklärung
                  </Link>
                  .
                </p>
              </div>
            </div>
          </section>
        </div>

        {/* Bottom spacing before global footer */}
        <div className="h-8" />
      </main>
    </div>
  );
}
