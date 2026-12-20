"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Code2, Shield } from "lucide-react";
import { getDemoStatus } from "@/lib/api";

const FALLBACK_VIDEO =
  "https://portfolio-xi-opal-35.vercel.app/videos/idea-to-venture-demo.mp4";
const FALLBACK_PORTFOLIO = "https://portfolio-xi-opal-35.vercel.app";
const FALLBACK_GITHUB =
  "https://github.com/ahmad-alhalwany/idea-to-venture-agents";
const FALLBACK_GUARDRAIL =
  "https://github.com/ahmad-alhalwany/eu-guardrail-slm";
const FALLBACK_RESEARCH =
  "https://github.com/ahmad-alhalwany/eu-guardrail-slm/blob/main/docs/research_summary_prompt_injection_audit.pdf";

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
  const caseStudy = demo?.case_study_url || portfolio;
  const guardrailRepo = demo?.guardrail_repo_url || FALLBACK_GUARDRAIL;
  const researchPdf = demo?.research_pdf_url || FALLBACK_RESEARCH;

  return (
    <div className="min-h-screen bg-[#0b1220] text-slate-100">
      <div className="pointer-events-none fixed inset-0 bg-[radial-gradient(ellipse_at_top,_rgba(56,189,248,0.18),_transparent_55%),radial-gradient(ellipse_at_bottom_right,_rgba(16,185,129,0.12),_transparent_40%)]" />

      <header className="relative z-10 mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-3 px-4 py-5">
        <span className="text-sm font-semibold tracking-wide text-cyan-300">
          Idea-to-Venture
        </span>
        <nav className="flex flex-wrap items-center gap-4 text-xs text-slate-400">
          <Link href="/examples" className="hover:text-white">
            Examples
          </Link>
          <Link href="/ideas/new" className="hover:text-white">
            Try live
          </Link>
          <Link href="/login" className="hover:text-white">
            Login
          </Link>
          <a href={github} target="_blank" rel="noreferrer" className="hover:text-white">
            GitHub
          </a>
        </nav>
      </header>

      <main className="relative z-10 mx-auto max-w-5xl px-4 pb-20 pt-6">
        <p className="mb-3 text-xs font-medium uppercase tracking-[0.2em] text-cyan-400/90">
          Live multi-agent demo
        </p>
        <h1 className="max-w-3xl text-3xl font-semibold leading-tight tracking-tight text-white sm:text-5xl">
          Idea-to-Venture
        </h1>
        <p className="mt-4 max-w-2xl text-sm leading-relaxed text-slate-300 sm:text-lg">
          A multi-agent pipeline that takes an employee idea through Intake → Evaluation →
          Market Analysis → Business Case → Critic with a mandatory human approval gate
          between every stage — built to demonstrate permissions (PostgreSQL RLS),
          structured evals, cost/failure operations, and prompt-injection screening at zero
          cloud LLM cost.
        </p>

        <div className="mt-7 flex flex-wrap gap-3">
          <Link
            href="/ideas/new"
            className="inline-flex items-center gap-2 rounded-lg bg-cyan-500 px-5 py-2.5 text-sm font-semibold text-slate-950 hover:bg-cyan-400"
          >
            Try live / test injection <ArrowRight className="h-4 w-4" />
          </Link>
          <Link
            href="/examples"
            className="inline-flex items-center gap-2 rounded-lg border border-slate-600 px-5 py-2.5 text-sm text-slate-200 hover:border-slate-400"
          >
            Browse examples (0 LLM)
          </Link>
          <a
            href={researchPdf}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-2 rounded-lg border border-slate-600 px-5 py-2.5 text-sm text-slate-200 hover:border-slate-400"
          >
            Research summary
          </a>
          <a
            href={github}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-2 rounded-lg border border-slate-600 px-5 py-2.5 text-sm text-slate-200 hover:border-slate-400"
          >
            <Code2 className="h-4 w-4" /> GitHub
          </a>
        </div>

        {demo?.examples_only && (
          <p className="mt-4 rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-sm text-amber-100">
            {demo.message}
          </p>
        )}

        <section className="mt-12 overflow-hidden rounded-2xl border border-slate-700/80 bg-slate-900/50 shadow-2xl shadow-cyan-950/30">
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

        <section className="mt-14">
          <h2 className="text-lg font-semibold text-white">Architecture</h2>
          <p className="mt-1 text-sm text-slate-400">
            LangGraph HITL · FastAPI · Postgres RLS · Redis caps · free LLM fallback ·
            eu-guardrail-slm checkpoints
          </p>
          <pre className="mt-4 overflow-x-auto rounded-xl border border-slate-700 bg-slate-950/80 p-4 text-[11px] leading-5 text-slate-300">
{`Recruiter → Landing (video) → Live guest / Examples (0 LLM)
                ↓
           FastAPI + LangGraph (interrupt per stage)
                ↓
     Groq → OpenRouter → Cloudflare → Gemini
                ↓
  Postgres (RLS + audit hash chain)  Redis (2 runs/day)
                ↓
  Guardrail /screen — binary SAFE/UNSAFE (v2_xlmr_base INT8)
  per-paragraph web_snippet screening · tau_fpr5_int8=0.97196 · fail-closed`}
          </pre>
        </section>

        <section className="mt-10 rounded-xl border border-slate-700/80 bg-slate-900/40 p-5">
          <div className="flex items-start gap-3">
            <Shield className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
            <div className="text-sm text-slate-300">
              <p className="font-medium text-slate-100">Research &amp; honest limits</p>
              <p className="mt-1 leading-relaxed">
                What runs live is a binary SAFE/UNSAFE prompt-injection classifier
                (ONNX INT8, <span className="font-mono">v2_xlmr_base</span>,{" "}
                <span className="font-mono">tau_fpr5 = 0.97196</span>), screening{" "}
                <span className="font-mono">user_input</span>,{" "}
                <span className="font-mono">web_snippet</span> (per-paragraph to prevent
                cross-paragraph false positives on German/Arabic pages), and{" "}
                <span className="font-mono">reviewer_comment</span>.
              </p>
              <p className="mt-2 leading-relaxed text-amber-200/90">
                <strong>Known limits:</strong> Strong on classic override injections, but
                under-calibrated for subtle task-aligned instructions and blind to false
                factual claims (e.g. fabricated competitor claims). Does not detect PII or
                assign sub-categories. Search-snippet URLs are marked{" "}
                <span className="font-mono">unverified</span>.
              </p>
              <p className="mt-2 leading-relaxed">
                Code:{" "}
                <a
                  href={guardrailRepo}
                  target="_blank"
                  rel="noreferrer"
                  className="text-cyan-300 underline-offset-2 hover:underline"
                >
                  eu-guardrail-slm
                </a>
                {" · "}Weights:{" "}
                <a
                  href="https://huggingface.co/ahmadahmad123a123a/eu-guardrail-slm-onnx"
                  target="_blank"
                  rel="noreferrer"
                  className="text-cyan-300 underline-offset-2 hover:underline"
                >
                  Hugging Face ONNX repo
                </a>
                {" · "}
                <a
                  href={researchPdf}
                  target="_blank"
                  rel="noreferrer"
                  className="text-cyan-300 underline-offset-2 hover:underline"
                >
                  Research summary (PDF)
                </a>
              </p>
              {demo?.guardrail_status === "warming_up" && (
                <p className="mt-3 text-amber-200/90">{demo.guardrail_message}</p>
              )}
            </div>
          </div>
        </section>

        <section className="mt-8 rounded-xl border border-slate-700/80 bg-slate-900/40 p-5">
          <div className="flex items-start gap-2">
            <Shield className="mt-0.5 h-4 w-4 text-emerald-400" />
            <div className="text-sm text-slate-300">
              <p className="font-medium text-slate-100">Privacy note</p>
              <p className="mt-1 leading-relaxed">
                If you run your own idea, the text is sent to third-party LLM providers
                (free tiers). Do not enter personal or confidential data. Guest ideas are
                deleted after 7 days. Guardrail statistics are stored without the text
                (a hash only), for the research deployment case study. Pre-computed
                examples need no LLM calls.
              </p>
            </div>
          </div>
        </section>

        <footer className="mt-12 flex flex-wrap gap-4 border-t border-slate-800 pt-6 text-xs text-slate-500">
          <a href={`${portfolio}/impressum`} className="hover:text-slate-300">
            Impressum
          </a>
          <a href={`${portfolio}/privacy`} className="hover:text-slate-300">
            Privacy
          </a>
          <a href={portfolio} className="hover:text-slate-300">
            Portfolio
          </a>
          <a href={guardrailRepo} className="hover:text-slate-300">
            eu-guardrail-slm
          </a>
        </footer>
      </main>
    </div>
  );
}
