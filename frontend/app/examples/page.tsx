"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useAuth } from "@/contexts/AuthContext";
import { getDemoStatus, listIdeas, type Idea } from "@/lib/api";
import { STAGE_META } from "@/lib/utils";
import { ArrowRight, Loader2, Lock } from "lucide-react";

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
  });

  const { data, isLoading } = useQuery({
    queryKey: ["ideas", "examples"],
    queryFn: () => listIdeas(0, 50),
    enabled: !!user,
  });

  const examples = (data?.items ?? []).filter((i) => i.is_example);
  const own = (data?.items ?? []).filter((i) => !i.is_example);

  return (
    <div className="min-h-screen bg-gray-50">
      <header className="border-b border-gray-100 bg-white">
        <div className="mx-auto flex max-w-4xl items-center justify-between px-4 py-4">
          <Link href="/" className="text-sm font-semibold text-gray-900">
            Idea-to-Venture
          </Link>
          <div className="flex gap-3 text-sm">
            <Link href="/ideas/new" className="text-blue-600 hover:underline">
              Run your own idea
            </Link>
            <Link href="/login" className="text-gray-500 hover:text-gray-800">
              Login
            </Link>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-4xl space-y-8 px-4 py-8">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">Example runs</h1>
          <p className="mt-1 text-sm text-gray-600">
            Fully pre-computed pipelines — browse every stage, approvals, and audit trail
            with zero LLM calls.
          </p>
          {demo && (
            <p className="mt-3 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs text-slate-600">
              {demo.message}
            </p>
          )}
        </div>

        {bootError && (
          <p className="text-sm text-red-600">{bootError}</p>
        )}

        {(authLoading || isLoading || !user) && (
          <div className="flex justify-center py-12">
            <Loader2 className="h-6 w-6 animate-spin text-blue-500" />
          </div>
        )}

        {user && (
          <>
            <section className="space-y-3">
              {examples.length === 0 && !isLoading && (
                <p className="text-sm text-gray-500">
                  No seeded examples yet. Run{" "}
                  <code className="rounded bg-gray-100 px-1">python -m scripts.seed_example_runs</code>{" "}
                  on the API host.
                </p>
              )}
              {examples.map((idea) => (
                <ExampleCard key={idea.id} idea={idea} />
              ))}
            </section>

            {own.length > 0 && (
              <section>
                <h2 className="mb-3 text-sm font-semibold uppercase tracking-wide text-gray-500">
                  Your guest runs
                </h2>
                <div className="space-y-3">
                  {own.map((idea) => (
                    <ExampleCard key={idea.id} idea={idea} />
                  ))}
                </div>
              </section>
            )}

            <div className="rounded-xl border border-dashed border-gray-300 bg-white p-6 text-center">
              <p className="text-sm text-gray-600 mb-3">
                Want HITL gates (Approve / Send back / Override) on a live agent run?
              </p>
              {demo?.examples_only ? (
                <p className="inline-flex items-center gap-2 text-sm text-amber-700">
                  <Lock className="h-4 w-4" /> Live runs paused — examples only
                </p>
              ) : (
                <Link
                  href="/ideas/new"
                  className="inline-flex items-center gap-2 rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700"
                >
                  Run your own idea <ArrowRight className="h-4 w-4" />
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
      className="block rounded-xl border border-gray-100 bg-white p-5 shadow-sm hover:border-blue-200"
    >
      <div className="flex items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <h2 className="font-semibold text-gray-900">{idea.title}</h2>
            {idea.is_example && (
              <span className="rounded-full bg-emerald-50 px-2 py-0.5 text-[10px] font-semibold uppercase text-emerald-700">
                Example
              </span>
            )}
          </div>
          <p className="mt-1 line-clamp-2 text-sm text-gray-500">{idea.description}</p>
        </div>
        <ArrowRight className="mt-1 h-4 w-4 text-gray-300" />
      </div>
      <div className="mt-3">
        <span
          className={`inline-flex rounded-full px-2.5 py-0.5 text-xs font-medium ${meta?.color ?? "bg-gray-100 text-gray-700"}`}
        >
          {meta?.label ?? idea.current_stage}
        </span>
      </div>
    </Link>
  );
}
