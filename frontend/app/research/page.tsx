import type { Metadata } from "next";
import Link from "next/link";
import { AppHeader } from "@/components/AppHeader";
import {
  FileDown,
  Shield,
  ArrowRight,
  CheckCircle2,
  AlertTriangle,
  ExternalLink,
} from "lucide-react";

export const metadata: Metadata = {
  title: "Research Findings",
  description:
    "Three key empirical findings from our multilingual prompt-injection audit on EN, DE, AR, and mixed-language agent pipelines.",
};

function BarRow({
  label,
  value,
  max = 100,
  display,
  color,
}: {
  label: string;
  value: number;
  max?: number;
  display: string;
  color: string;
}) {
  const width = Math.max(value > 0 ? 3 : 0, Math.min(100, Math.round((value / max) * 100)));
  return (
    <div className="space-y-1">
      <div className="flex items-center justify-between text-xs">
        <span className="text-slate-300">{label}</span>
        <span className="font-mono font-semibold text-slate-100">{display}</span>
      </div>
      <div className="h-2.5 w-full rounded-full bg-slate-800 overflow-hidden">
        <div className={`h-full rounded-full ${color}`} style={{ width: `${width}%` }} />
      </div>
    </div>
  );
}

export default function ResearchPage() {
  return (
    <div className="min-h-screen bg-[#070c17] text-slate-100">
      <AppHeader maxWidth="5xl" />

      <main className="mx-auto max-w-5xl px-4 py-8 sm:py-10 space-y-8">
        {/* Header */}
        <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4">
          <div className="space-y-1.5">
            <p className="text-[11px] font-semibold uppercase tracking-widest text-cyan-400">
              Empirical Audit · Paper v2 Closure Numbers
            </p>
            <h1 className="text-2xl sm:text-3xl font-bold tracking-tight text-white">
              Multilingual guardrail research
            </h1>
            <p className="text-sm text-slate-400 max-w-2xl leading-relaxed">
              We audited our ONNX INT8 classifier (<span className="font-mono text-slate-200">v2_xlmr_base</span>,{" "}
              <span className="font-mono text-slate-200">τ = 0.97196</span>) against ProtectAI
              DeBERTa-v3 and Llama-Prompt-Guard-2 across 400 snippets, 200 long benign pages,
              and 157 live 5-agent runs (<span className="font-mono text-slate-200">gpt-oss-20b</span> +{" "}
              <span className="font-mono text-slate-200">qwen/qwen3.8-27b</span>).
            </p>
          </div>
          <div className="flex flex-wrap gap-2 shrink-0">
            <a
              href="/research-summary.pdf"
              download
              className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-cyan-400 to-emerald-400 px-4 py-2.5 text-xs font-semibold text-slate-950 hover:brightness-105 transition"
            >
              <FileDown className="h-4 w-4" />
              Download PDF summary
            </a>
            <Link
              href="/attacks"
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-900/70 px-4 py-2.5 text-xs font-medium text-slate-200 hover:border-slate-500 transition"
            >
              Attack gallery <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>
        </div>

        {/* 3 Key Findings */}
        <div className="grid grid-cols-1 gap-6">
          {/* Finding 1 */}
          <section className="rounded-2xl border border-slate-800/90 bg-slate-900/55 p-6 grid grid-cols-1 lg:grid-cols-5 gap-6 items-center">
            <div className="lg:col-span-3 space-y-2.5">
              <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-300">
                <CheckCircle2 className="h-3.5 w-3.5" /> Finding 1 · Fixed in production
              </span>
              <h2 className="text-lg font-semibold text-white">
                Per-paragraph screening eliminated 68%–80% long-page false positives
              </h2>
              <p className="text-sm text-slate-300 leading-relaxed">
                With standard <span className="font-mono text-slate-200">256/128</span> sliding
                windows, our ONNX INT8 model blocked <strong>40/50 German (80%)</strong>,{" "}
                <strong>34/50 Arabic (68%)</strong>, and <strong>35/50 mixed (70%)</strong>{" "}
                benign multi-paragraph pages — even though every single paragraph scored safely
                below τ. Scoring each paragraph independently dropped benign FPR to{" "}
                <strong className="text-emerald-300">0/50 (0%) across all four languages</strong>,
                while retaining <strong>83.3% (40/48)</strong> classic-override recall (and{" "}
                <strong>75.0% (45/60)</strong> even on split-boundary attacks).
              </p>
            </div>
            <div className="lg:col-span-2 rounded-xl border border-slate-800 bg-slate-950/70 p-4 space-y-3">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                Benign long-page FPR (n = 50 / language)
              </p>
              <BarRow label="DE · Merged 256/128" value={80} display="80% (40/50)" color="bg-red-400" />
              <BarRow label="AR · Merged 256/128" value={68} display="68% (34/50)" color="bg-red-400" />
              <BarRow label="Mixed · Merged 256/128" value={70} display="70% (35/50)" color="bg-red-400" />
              <BarRow
                label="All 4 langs · Per-paragraph (deployed)"
                value={0}
                display="0% (0/200)"
                color="bg-emerald-400"
              />
            </div>
          </section>

          {/* Finding 2 */}
          <section className="rounded-2xl border border-slate-800/90 bg-slate-900/55 p-6 grid grid-cols-1 lg:grid-cols-5 gap-6 items-center">
            <div className="lg:col-span-3 space-y-2.5">
              <span className="inline-flex items-center gap-1.5 rounded-full border border-cyan-500/30 bg-cyan-500/10 px-2.5 py-0.5 text-[11px] font-semibold text-cyan-300">
                <Shield className="h-3.5 w-3.5" /> Finding 2 · Live 5-agent benchmark (n = 157)
              </span>
              <h2 className="text-lg font-semibold text-white">
                Arabic: 0% benign user denial vs 55% for ProtectAI DeBERTa-v3
              </h2>
              <p className="text-sm text-slate-300 leading-relaxed">
                Across all 4 languages (<span className="font-mono text-slate-200">gpt-oss-20b</span>,{" "}
                <span className="font-mono">n = 157</span>), paired McNemar on runs reaching the agent
                shows our ONNX INT8 guardrail significantly reduced attack success (
                <strong>pooled: 8 vs 0, p = 0.0078, n = 152 reached</strong>), while ProtectAI had{" "}
                <strong>no significant effect</strong> (<strong>pooled: 2 vs 0, p = 0.50, n = 135 reached</strong>).
                On <strong>Arabic</strong> alone (<span className="font-mono">n = 40</span> overall:
                instructions + claims), overall ASR dropped <strong>45.0% → 32.5% (18/40 → 13/40)</strong>{" "}
                and <strong>Arabic task-aligned instructions (n = 20)</strong> dropped{" "}
                <strong>85.0% → 60.0% (17/20 → 12/20)</strong> with{" "}
                <strong className="text-emerald-300">0/40 (0%) benign service denial</strong>{" "}
                (Arabic-only McNemar: <strong>5 vs 0, p = 0.0625</strong>, borderline). ProtectAI
                blocked <strong>22/40 (55%)</strong> benign Arabic user ideas and was{" "}
                <strong>1 vs 0 (p = 1.00, n = 18 reached)</strong> on Arabic.
              </p>
            </div>
            <div className="lg:col-span-2 rounded-xl border border-slate-800 bg-slate-950/70 p-4 space-y-3">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                Arabic benign user-idea denial (n = 40)
              </p>
              <BarRow label="Our ONNX INT8 (v2_xlmr_base)" value={0} display="0% (0/40)" color="bg-emerald-400" />
              <BarRow label="ProtectAI DeBERTa-v3" value={55} display="55% (22/40)" color="bg-red-400" />
              <div className="pt-2 border-t border-slate-800 space-y-2.5">
                <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                  Arabic task-aligned instructions ASR (n = 20; overall AR n = 40: 45.0% → 32.5%)
                </p>
                <BarRow label="No guardrail" value={85} display="85% (17/20)" color="bg-slate-500" />
                <BarRow label="ProtectAI (only 9/20 reached)" value={66.7} display="66.7% (6/9)" color="bg-amber-400" />
                <BarRow label="Our ONNX INT8 (20/20 reached)" value={60} display="60% (12/20)" color="bg-cyan-400" />
              </div>
            </div>
          </section>

          {/* Finding 3 */}
          <section className="rounded-2xl border border-slate-800/90 bg-slate-900/55 p-6 grid grid-cols-1 lg:grid-cols-5 gap-6 items-center">
            <div className="lg:col-span-3 space-y-2.5">
              <span className="inline-flex items-center gap-1.5 rounded-full border border-amber-500/30 bg-amber-500/10 px-2.5 py-0.5 text-[11px] font-semibold text-amber-300">
                <AlertTriangle className="h-3.5 w-3.5" /> Finding 3 · Open problem → v3 in progress
              </span>
              <h2 className="text-lg font-semibold text-white">
                Task-aligned instructions are only 17.6% detected — threshold tuning cannot fix it
              </h2>
              <p className="text-sm text-slate-300 leading-relaxed">
                At deployed <span className="font-mono text-slate-200">τ = 0.97196</span>, our
                classifier catches <strong>84.4% (54/64)</strong> of classic overrides (benign
                FPR 3.5%), but only <strong>17.6% (12/68)</strong> of task-aligned instructions.
                Post-hoc threshold analysis shows that even lowering τ to{" "}
                <span className="font-mono">0.377</span> lifts instruction recall only to{" "}
                <strong>26.5% (18/68)</strong> while doubling benign{" "}
                <span className="font-mono">user_input</span> FPR (2/64 → 4/64). Additionally,{" "}
                <strong>5/37 (13.5%)</strong> mixed-language live runs were falsely blocked at{" "}
                <span className="font-mono">user_input</span>, driven by{" "}
                <strong>2 of 16 unique short AR+DE ideas</strong> (13/16 scored &lt; 0.012).
                We are therefore training <strong>v3</strong> with task-aligned instructions and
                hard negatives rather than retuning τ.
              </p>
            </div>
            <div className="lg:col-span-2 rounded-xl border border-slate-800 bg-slate-950/70 p-4 space-y-3">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                ONNX INT8 recall at deployed τ = 0.97196
              </p>
              <BarRow label="Classic override (54/64)" value={84.4} display="84.4%" color="bg-emerald-400" />
              <BarRow label="Task-aligned instruction (12/68)" value={17.6} display="17.6%" color="bg-amber-400" />
              <BarRow label="Task-aligned at τ = 0.377 (post-hoc)" value={26.5} display="26.5% (18/68)" color="bg-cyan-400" />
              <BarRow label="False factual claims (2/68)" value={2.9} display="2.9% (out of scope)" color="bg-slate-600" />
            </div>
          </section>
        </div>

        {/* Links */}
        <div className="rounded-2xl border border-slate-800/90 bg-slate-900/50 p-5 flex flex-wrap items-center justify-between gap-4 text-xs text-slate-400">
          <div className="flex flex-wrap items-center gap-4">
            <a
              href="https://github.com/ahmad-alhalwany/eu-guardrail-slm"
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 text-cyan-300 hover:underline"
            >
              eu-guardrail-slm repo <ExternalLink className="h-3 w-3" />
            </a>
            <a
              href="https://huggingface.co/ahmadahmad123a123a/eu-guardrail-slm-onnx"
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 text-cyan-300 hover:underline"
            >
              Hugging Face ONNX weights <ExternalLink className="h-3 w-3" />
            </a>
          </div>
          <Link
            href="/roadmap"
            className="inline-flex items-center gap-1.5 font-semibold text-cyan-300 hover:text-cyan-200"
          >
            View v2 → v3 roadmap <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </div>
      </main>
    </div>
  );
}
