"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { createIdea, getDemoStatus } from "@/lib/api";
import { useAuth } from "@/contexts/AuthContext";
import Link from "next/link";
import { ArrowLeft, Loader2, Lightbulb } from "lucide-react";

export default function NewIdeaPage() {
  const router = useRouter();
  const qc = useQueryClient();
  const { user, loading: authLoading, ensureGuest } = useAuth();
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");

  useEffect(() => {
    if (authLoading || user) return;
    ensureGuest().catch(() => undefined);
  }, [authLoading, user, ensureGuest]);

  const { data: demo } = useQuery({
    queryKey: ["demo-status"],
    queryFn: getDemoStatus,
  });

  const { mutate, isPending, error } = useMutation({
    mutationFn: createIdea,
    onSuccess: (idea) => {
      qc.invalidateQueries({ queryKey: ["ideas"] });
      router.push(`/ideas/${idea.id}`);
    },
  });

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (demo?.examples_only) return;
    mutate({ title, description });
  };

  const maxChars = demo?.max_idea_chars ?? 4000;

  return (
    <div className="min-h-screen bg-gray-50">
      <header className="bg-white border-b border-gray-100">
        <div className="max-w-2xl mx-auto px-4 py-4">
          <Link href="/examples" className="inline-flex items-center gap-2 text-sm text-gray-500 hover:text-gray-900">
            <ArrowLeft className="w-4 h-4" /> Examples
          </Link>
        </div>
      </header>

      <main className="max-w-2xl mx-auto px-4 py-8">
        <div className="flex items-center gap-3 mb-6">
          <div className="w-10 h-10 rounded-xl bg-blue-50 flex items-center justify-center">
            <Lightbulb className="w-5 h-5 text-blue-600" />
          </div>
          <div>
            <h1 className="text-xl font-bold text-gray-900">Run your own idea</h1>
            <p className="text-sm text-gray-500">
              Guest session — no signup. Text is sent to third-party LLM providers.
            </p>
          </div>
        </div>

        {demo?.examples_only ? (
          <div className="rounded-2xl border border-amber-200 bg-amber-50 p-6 text-sm text-amber-900">
            {demo.message}{" "}
            <Link href="/examples" className="font-medium underline">
              Browse examples
            </Link>
          </div>
        ) : (
          <div className="bg-white rounded-2xl border border-gray-100 p-6 shadow-sm">
            <form onSubmit={handleSubmit} className="space-y-5">
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1.5">
                  Title <span className="text-gray-400 font-normal">(5–500 chars)</span>
                </label>
                <input
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="e.g. AI-powered invoice processing"
                  minLength={5}
                  maxLength={500}
                  required
                  className="w-full px-3 py-2.5 border border-gray-200 rounded-lg text-sm text-gray-900 bg-white placeholder:text-gray-400 focus:outline-none focus:ring-2 focus:ring-blue-500"
                />
              </div>

              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1.5">
                  Description
                </label>
                <textarea
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  placeholder="Describe the problem, the solution, the expected impact… Do not enter personal data."
                  minLength={20}
                  required
                  rows={6}
                  className="w-full px-3 py-2.5 border border-gray-200 rounded-lg text-sm text-gray-900 bg-white placeholder:text-gray-400 focus:outline-none focus:ring-2 focus:ring-blue-500 resize-none"
                />
                <p className="text-xs text-gray-400 mt-1">
                  {title.length + description.length} / {maxChars} characters
                </p>
              </div>

              <p className="text-xs text-gray-500 bg-gray-50 rounded-lg px-3 py-2">
                Privacy: inputs may be sent to Groq / Gemini / OpenRouter / Cloudflare.
                Guest data is deleted after 7 days. Limit: {demo?.guest_runs_per_day ?? 2} run(s)/day.
              </p>

              {error && (
                <p className="text-sm text-red-600">
                  {error instanceof Error ? error.message : "Failed to create idea"}
                </p>
              )}

              <button
                type="submit"
                disabled={isPending || !user}
                className="w-full py-2.5 bg-blue-600 text-white text-sm font-medium rounded-lg hover:bg-blue-700 disabled:opacity-50 flex items-center justify-center gap-2"
              >
                {isPending ? <Loader2 className="w-4 h-4 animate-spin" /> : null}
                Start pipeline
              </button>
            </form>
          </div>
        )}
      </main>
    </div>
  );
}
