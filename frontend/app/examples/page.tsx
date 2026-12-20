"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useAuth } from "@/contexts/AuthContext";
import { getDemoStatus, listIdeas, type Idea } from "@/lib/api";
import { STAGE_META } from "@/lib/utils";
import { AppHeader } from "@/components/AppHeader";
import { ArrowRight, Lock, Sparkles, ShieldAlert } from "lucide-react";

function CardSkeleton() {
  return (
    <div className="rounded-2xl border border-slate-800/90 bg-slate-900/50 p-5 animate-pulse space-y-3">
      <div className="h-4 w-2/5 rounded bg-slate-800" />
      <div className="h-3 w-4/5 rounded bg-slate-800/70" />
      <div className="h-5 w-24 rounded-full bg-slate-800/70" />
    </div>
  );
}

export default function ExamplesPage() {
  const { user, loading: authLoading, ensureGuest } = useAuth();
  const [bootError, setBootError] = useState<string | null>(null);

  useEffect(() => {
    if (authLoading) return;
    if (user) return;
    ensureGuest().catch((e: Error) => setBootError(e.message));
  }, [authLoading, user, ensureGuest]);

  const { data: demo } = useQuery({
    queryKey: ["demo-status"],
    queryFn: getDemoStatus,
    staleTime: 60_000,
  });

  const { data, isLoading } = useQuery({
    queryKey: ["ideas", "examples"],
    queryFn: () => listIdeas(0, 50),
    enabled: !!user,
  });

  const examples = (data?.items ?? []).filter((i) => i.is_example);
  const own = (data?.items ?? []).filter((i) => !i.is_example);

  return (
    <div className="min-h-screen bg-[#070c17] text-slate-100">
      <AppHeader maxWidth="4xl" />

      <main className="mx-auto max-w-4xl space-y-8 px-4 py-8">
        <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4">
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-widest text-cyan-400">
              Pre-computed snapshots
            </p>
            <h1 className="mt-1 text-2xl font-bold tracking-tight text-white">
              Sample runs
            </h1>
            <p className="mt-1 text-sm text-slate-400 max-w-2xl">
              Explore completed 5-agent pipelines — every stage output, HITL approval
              decision, cost breakdown, guardrail events, and SHA-256 audit verification.
            </p>
          </div>
          {!demo?.examples_only && (
            <Link
              href="/ideas/new"
              className="inline-flex items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-cyan-400 to-emerald-400 px-4 py-2.5 text-xs font-semibold text-slate-950 hover:brightness-105 transition shrink-0 shadow-sm shadow-cyan-500/20"
            >
              <Sparkles className="h-3.5 w-3.5" />
              Run live / test injection
            </Link>
          )}
        </div>

        {demo && (
          <div
            className={`rounded-xl border px-4 py-3 text-xs flex items-center justify-between gap-3 flex-wrap ${
              demo.examples_only
                ? "border-amber-500/35 bg-amber-500/10 text-amber-100"
                : "border-slate-800/90 bg-slate-900/60 text-slate-300"
            }`}
          >
            <span>{demo.message}</span>
            {demo.guardrail_status === "warming_up" && (
              <span className="font-medium text-amber-300">{demo.guardrail_message}</span>
            )}
          </div>
        )}

        {bootError && (
          <div className="rounded-xl border border-red-500/35 bg-red-500/10 px-4 py-3 text-sm text-red-200">
            {bootError}
          </div>
        )}

        {(authLoading || isLoading || !user) && (
          <div className="space-y-3">
            <CardSkeleton />
            <CardSkeleton />
            <CardSkeleton />
          </div>
        )}

        {user && !isLoading && (
          <>
            <section className="space-y-3">
              {examples.length === 0 && (
                <div className="rounded-2xl border border-slate-800/90 bg-slate-900/50 p-6 text-sm text-slate-400">
                  No seeded examples yet. Run{" "}
                  <code className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-xs text-slate-200">
                    python -m scripts.seed_example_runs
                  </code>{" "}
                  on the API host.
                </div>
              )}
              {examples.map((idea) => (
                <ExampleCard key={idea.id} idea={idea} />
              ))}
            </section>

            {own.length > 0 && (
              <section>
                <h2 className="mb-3 text-xs font-semibold uppercase tracking-wider text-slate-400">
                  Your guest runs ({own.length})
                </h2>
                <div className="space-y-3">
                  {own.map((idea) => (
                    <ExampleCard key={idea.id} idea={idea} />
                  ))}
                </div>
              </section>
            )}

            <div className="rounded-2xl border border-slate-800/90 bg-slate-900/60 p-6 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
              <div className="space-y-1">
                <p className="text-sm font-semibold text-white flex items-center gap-2">
                  <ShieldAlert className="h-4 w-4 text-cyan-400" />
                  Test live HITL gates or try a prompt injection
                </p>
                <p className="text-xs text-slate-400">
                  Pick a 1-click EN/DE/AR preset or fire an injection sample against the
                  live ONNX INT8 guardrail.
                </p>
              </div>
              {demo?.examples_only ? (
                <p className="inline-flex items-center gap-2 rounded-lg bg-amber-500/15 border border-amber-500/30 px-3 py-2 text-xs font-medium text-amber-200 shrink-0">
                  <Lock className="h-3.5 w-3.5" /> Live runs paused
                </p>
              ) : (
                <Link
                  href="/ideas/new"
                  className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-cyan-400 to-emerald-400 px-4 py-2.5 text-sm font-semibold text-slate-950 hover:brightness-105 transition shrink-0 shadow-sm"
                >
                  Open live runner <ArrowRight className="h-4 w-4" />
                </Link>
              )}
            </div>
          </>
        )}
      </main>
    </div>
  );
}

function ExampleCard({ idea }: { idea: Idea }) {
  const meta = STAGE_META[idea.current_stage];
  return (
    <Link
      href={`/ideas/${idea.id}`}
      className="group block rounded-2xl border border-slate-800/90 bg-slate-900/55 p-5 hover:border-cyan-500/50 hover:bg-slate-900/80 transition-all"
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="font-semibold text-white group-hover:text-cyan-300 transition-colors">
              {idea.title}
            </h2>
            {idea.is_example && (
              <span className="rounded-full bg-emerald-500/10 border border-emerald-500/30 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-emerald-300">
                Example
              </span>
            )}
          </div>
          <p className="mt-1.5 line-clamp-2 text-sm text-slate-400 leading-relaxed">
            {idea.description}
          </p>
        </div>
        <ArrowRight className="mt-1 h-4 w-4 text-slate-500 group-hover:text-cyan-400 group-hover:translate-x-0.5 transition-all shrink-0" />
      </div>
      <div className="mt-4 flex items-center justify-between gap-2">
        <span className="inline-flex rounded-full bg-slate-800 border border-slate-700/80 px-2.5 py-0.5 text-xs font-medium text-cyan-200">
          {meta?.label ?? idea.current_stage}
        </span>
        <span className="text-xs text-slate-500">
          {new Date(idea.created_at).toLocaleDateString()}
        </span>
      </div>
    </Link>
  );
}
