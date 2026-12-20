"use client";

import { useQuery } from "@tanstack/react-query";
import { useAuth } from "@/contexts/AuthContext";
import { listIdeas, type Idea } from "@/lib/api";
import { STAGE_META } from "@/lib/utils";
import { AppHeader } from "@/components/AppHeader";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { Lightbulb, Plus, Loader2, ArrowRight, Search } from "lucide-react";

const FILTER_STAGES = [
  "all",
  "intake",
  "evaluation",
  "market_analysis",
  "business_case",
  "critic",
  "venture_ready",
  "rejected",
] as const;

function StageBadge({ stage }: { stage: string }) {
  const meta = STAGE_META[stage];
  return (
    <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-slate-800 border border-slate-700/80 text-cyan-200">
      {meta?.label ?? stage}
    </span>
  );
}

function IdeaCard({ idea }: { idea: Idea }) {
  return (
    <Link href={`/ideas/${idea.id}`} className="block">
      <div className="bg-slate-900/55 border border-slate-800/90 rounded-2xl p-5 hover:border-cyan-500/50 hover:bg-slate-900/80 transition-all cursor-pointer group">
        <div className="flex items-start justify-between gap-3">
          <div className="flex-1 min-w-0">
            <div className="flex items-center gap-2 flex-wrap">
              <h3 className="font-semibold text-white truncate group-hover:text-cyan-300 transition-colors">
                {idea.title}
              </h3>
              {idea.is_example && (
                <span className="rounded-full bg-emerald-500/10 border border-emerald-500/30 px-2 py-0.5 text-[10px] font-semibold uppercase text-emerald-300">
                  Example
                </span>
              )}
            </div>
            <p className="text-sm text-slate-400 mt-1.5 line-clamp-2 leading-relaxed">
              {idea.description}
            </p>
          </div>
          <ArrowRight className="w-4 h-4 text-slate-500 group-hover:text-cyan-400 group-hover:translate-x-0.5 flex-shrink-0 mt-1 transition-all" />
        </div>
        <div className="flex items-center justify-between mt-4">
          <StageBadge stage={idea.current_stage} />
          <span className="text-xs text-slate-500">
            {new Date(idea.created_at).toLocaleDateString()}
          </span>
        </div>
      </div>
    </Link>
  );
}

export default function IdeasPage() {
  const { user, loading: authLoading } = useAuth();
  const router = useRouter();
  const [stageFilter, setStageFilter] = useState<string>("all");
  const [query, setQuery] = useState("");

  useEffect(() => {
    if (!authLoading && !user) router.push("/login");
  }, [user, authLoading, router]);

  const { data, isLoading, error } = useQuery({
    queryKey: ["ideas"],
    queryFn: () => listIdeas(),
    enabled: !!user,
  });

  const filtered = useMemo(() => {
    const items = data?.items ?? [];
    const q = query.trim().toLowerCase();
    return items.filter((idea) => {
      if (stageFilter !== "all" && idea.current_stage !== stageFilter) return false;
      if (q && !`${idea.title} ${idea.description}`.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [data?.items, stageFilter, query]);

  if (authLoading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-[#070c17]">
        <Loader2 className="w-6 h-6 animate-spin text-cyan-400" />
      </div>
    );
  }

  if (!user) return null;

  return (
    <div className="min-h-screen bg-[#070c17] text-slate-100">
      <AppHeader maxWidth="4xl" />

      <main className="max-w-4xl mx-auto px-4 py-8 space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-2xl font-bold tracking-tight text-white">Ideas</h1>
            <p className="text-sm text-slate-400 mt-0.5">
              {data
                ? `${filtered.length} of ${data.total} idea${data.total !== 1 ? "s" : ""}`
                : "Loading..."}
            </p>
          </div>
          <Link
            href="/ideas/new"
            className="inline-flex items-center gap-2 px-4 py-2.5 bg-gradient-to-r from-cyan-400 to-emerald-400 text-slate-950 text-sm font-semibold rounded-xl hover:brightness-105 transition-colors shadow-sm"
          >
            <Plus className="w-4 h-4" />
            New Idea
          </Link>
        </div>

        {/* Search + Stage Filter */}
        <div className="space-y-3">
          <div className="relative">
            <Search className="w-4 h-4 text-slate-500 absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Filter ideas by title or description..."
              className="w-full pl-10 pr-4 py-2.5 rounded-xl border border-slate-800 bg-slate-900/70 text-sm text-slate-100 placeholder:text-slate-500 focus:outline-none focus:ring-2 focus:ring-cyan-500/60"
            />
          </div>
          <div className="flex flex-wrap gap-1.5">
            {FILTER_STAGES.map((st) => {
              const active = stageFilter === st;
              const label = st === "all" ? "All stages" : STAGE_META[st]?.label ?? st;
              return (
                <button
                  key={st}
                  type="button"
                  onClick={() => setStageFilter(st)}
                  className={`rounded-full px-3 py-1 text-xs font-medium transition-colors ${
                    active
                      ? "bg-cyan-500/20 text-cyan-200 border border-cyan-500/40"
                      : "bg-slate-900/60 border border-slate-800 text-slate-400 hover:border-slate-700 hover:text-slate-200"
                  }`}
                >
                  {label}
                </button>
              );
            })}
          </div>
        </div>

        {isLoading && (
          <div className="space-y-3">
            {[1, 2, 3].map((n) => (
              <div
                key={n}
                className="rounded-2xl border border-slate-800/90 bg-slate-900/50 p-5 animate-pulse space-y-3"
              >
                <div className="h-4 w-2/5 rounded bg-slate-800" />
                <div className="h-3 w-4/5 rounded bg-slate-800/70" />
                <div className="h-5 w-24 rounded-full bg-slate-800/70" />
              </div>
            ))}
          </div>
        )}

        {error && (
          <div className="rounded-xl border border-red-500/35 bg-red-500/10 p-4 text-sm text-red-200">
            Failed to load ideas: {(error as Error).message}
          </div>
        )}

        {!isLoading && !error && filtered.length === 0 && (
          <div className="rounded-2xl border border-slate-800/90 bg-slate-900/50 p-10 text-center space-y-3">
            <Lightbulb className="w-8 h-8 text-slate-600 mx-auto" />
            <p className="text-sm font-medium text-slate-300">No ideas match your filter</p>
            <Link
              href="/ideas/new"
              className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-gradient-to-r from-cyan-400 to-emerald-400 text-slate-950 text-xs font-semibold hover:brightness-105"
            >
              <Plus className="w-3.5 h-3.5" /> Submit your first idea
            </Link>
          </div>
        )}

        {!isLoading && !error && filtered.length > 0 && (
          <div className="space-y-3">
            {filtered.map((idea) => (
              <IdeaCard key={idea.id} idea={idea} />
            ))}
          </div>
        )}
      </main>
    </div>
  );
}
