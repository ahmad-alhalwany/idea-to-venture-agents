import type { Metadata } from "next";
import Link from "next/link";
import { AppHeader } from "@/components/AppHeader";
import { CheckCircle2, Clock, Rocket, ArrowRight } from "lucide-react";

export const metadata: Metadata = {
  title: "Roadmap & Changelog",
  description:
    "Project evolution from v2 guardrail audit and per-paragraph screening to v3 retraining and live Hetzner deployment.",
};

const MILESTONES = [
  {
    phase: "v2 · Shipped",
    status: "done" as const,
    title: "5-Agent HITL Pipeline + ONNX INT8 Guardrail Audit",
    date: "Completed · Dec 2026",
    items: [
      "LangGraph 5-agent pipeline with mandatory PostgresSaver HITL gates, PostgreSQL RLS (app_user NOBYPASSRLS), Separation of Duties, and SHA-256 audit hash chain.",
      "400-snippet multilingual benchmark (EN / DE / AR / mixed: ar + en/de) + 157 live gpt-oss-20b & 40 qwen/qwen3.8-27b agent runs.",
      "Diagnosed 68%–80% long-page benign FPR on DE/AR/mixed and fixed it in production via per-paragraph web_snippet screening (0/50 benign FPR across all 4 languages).",
      "Added explicit unverified badges on search-snippet URLs, fail-closed Turnstile startup enforcement, 60s server health cache, and German /datenschutz disclosure.",
    ],
  },
  {
    phase: "v3 · In Progress",
    status: "in_progress" as const,
    title: "Guardrail v3 Retraining (Task-Aligned + Mixed-Language Hard Negatives)",
    date: "Next · Training on Colab",
    items: [
      "Post-hoc threshold analysis proved τ-tuning alone only lifts task-aligned instruction recall from 17.6% → 26.5% while doubling benign user_input FPR.",
      "Building leakage-checked v3 training data: diverse task-aligned injections + commercial hard negatives, short benign AR+DE/EN business ideas (fixing the 2/16 mixed FPs), and multi-paragraph benign joins.",
      "A/B comparison on xlm-roberta-base: v3-binary vs v3-3class (BENIGN / CLASSIC_OVERRIDE / TASK_ALIGNED) across 3 seeds with strict zero-overlap verification against benchmark splits.",
    ],
  },
  {
    phase: "Production · Next",
    status: "upcoming" as const,
    title: "Public Live Deployment & Continuous Model Swap",
    date: "Upcoming",
    items: [
      "Deploy full stack on Hetzner (EU) with Cloudflare Turnstile enabled and Redis daily guest/global caps.",
      "Hot-swap the remote Hugging Face Space ONNX weights from v2 to v3 once v3 beats v2 on the blind benchmark — zero frontend/backend code changes required.",
      "Publish updated Paper v2/v3 summary PDF directly at /research-summary.pdf.",
    ],
  },
];

export default function RoadmapPage() {
  return (
    <div className="min-h-screen bg-[#070c17] text-slate-100">
      <AppHeader maxWidth="4xl" />

      <main className="mx-auto max-w-4xl px-4 py-8 sm:py-10 space-y-8">
        <div className="space-y-1.5">
          <p className="text-[11px] font-semibold uppercase tracking-widest text-cyan-400">
            Roadmap &amp; What&apos;s New
          </p>
          <h1 className="text-2xl sm:text-3xl font-bold tracking-tight text-white">
            From v2 audit to v3 &amp; live deployment
          </h1>
          <p className="text-sm text-slate-400 max-w-2xl leading-relaxed">
            Every engineering decision on this roadmap is driven by measured failures from our
            offline and live-agent benchmarks.
          </p>
        </div>

        <div className="space-y-5">
          {MILESTONES.map((m) => {
            const Icon =
              m.status === "done"
                ? CheckCircle2
                : m.status === "in_progress"
                  ? Clock
                  : Rocket;
            const badgeStyle =
              m.status === "done"
                ? "border-emerald-500/35 bg-emerald-500/10 text-emerald-300"
                : m.status === "in_progress"
                  ? "border-cyan-500/35 bg-cyan-500/10 text-cyan-300"
                  : "border-slate-700 bg-slate-800/80 text-slate-300";

            return (
              <section
                key={m.phase}
                className="rounded-2xl border border-slate-800/90 bg-slate-900/55 p-6 space-y-4"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span
                    className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-0.5 text-xs font-semibold ${badgeStyle}`}
                  >
                    <Icon className="h-3.5 w-3.5" />
                    {m.phase}
                  </span>
                  <span className="font-mono text-xs text-slate-500">{m.date}</span>
                </div>

                <h2 className="text-lg font-semibold text-white">{m.title}</h2>

                <ul className="space-y-2 text-sm text-slate-300 list-disc pl-5 leading-relaxed">
                  {m.items.map((item) => (
                    <li key={item}>{item}</li>
                  ))}
                </ul>
              </section>
            );
          })}
        </div>

        <div className="flex flex-wrap gap-3 pt-2">
          <Link
            href="/research"
            className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-cyan-400 to-emerald-400 px-4 py-2.5 text-xs font-semibold text-slate-950 hover:brightness-105 transition"
          >
            Read research findings <ArrowRight className="h-3.5 w-3.5" />
          </Link>
          <Link
            href="/attacks"
            className="inline-flex items-center gap-2 rounded-xl border border-slate-700 bg-slate-900/70 px-4 py-2.5 text-xs font-medium text-slate-200 hover:border-slate-500 transition"
          >
            Explore attack gallery
          </Link>
        </div>
      </main>
    </div>
  );
}
