"use client";

import { useQuery } from "@tanstack/react-query";
import { useAuth } from "@/contexts/AuthContext";
import { listIdeas, type Idea } from "@/lib/api";
import { STAGE_META } from "@/lib/utils";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { Lightbulb, Plus, LogOut, Loader2, ArrowRight } from "lucide-react";

function StageBadge({ stage }: { stage: string }) {
  const meta = STAGE_META[stage] ?? { label: stage, color: "bg-gray-100 text-gray-700" };
  return (
    <span className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium ${meta.color}`}>
      {meta.label}
    </span>
  );
}

function IdeaCard({ idea }: { idea: Idea }) {
  return (
    <Link href={`/ideas/${idea.id}`}>
      <div className="bg-white border border-gray-100 rounded-xl p-5 hover:shadow-md hover:border-blue-200 transition-all cursor-pointer group">
        <div className="flex items-start justify-between gap-3">
          <div className="flex-1 min-w-0">
            <h3 className="font-semibold text-gray-900 truncate group-hover:text-blue-600 transition-colors">
              {idea.title}
            </h3>
            <p className="text-sm text-gray-500 mt-1 line-clamp-2">{idea.description}</p>
          </div>
          <ArrowRight className="w-4 h-4 text-gray-300 group-hover:text-blue-500 flex-shrink-0 mt-1 transition-colors" />
        </div>
        <div className="flex items-center justify-between mt-4">
          <StageBadge stage={idea.current_stage} />
          <span className="text-xs text-gray-400">
            {new Date(idea.created_at).toLocaleDateString()}
          </span>
        </div>
      </div>
    </Link>
  );
}

export default function IdeasPage() {
  const { user, loading: authLoading, logout } = useAuth();
  const router = useRouter();

  useEffect(() => {
    if (!authLoading && !user) router.push("/login");
  }, [user, authLoading, router]);

  const { data, isLoading, error } = useQuery({
    queryKey: ["ideas"],
    queryFn: () => listIdeas(),
    enabled: !!user,
  });

  if (authLoading) return (
    <div className="min-h-screen flex items-center justify-center">
      <Loader2 className="w-6 h-6 animate-spin text-blue-500" />
    </div>
  );

  if (!user) return null;

  return (
    <div className="min-h-screen bg-gray-50">
      {/* Header */}
      <header className="bg-white border-b border-gray-100 sticky top-0 z-10">
        <div className="max-w-4xl mx-auto px-4 py-4 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <div className="w-8 h-8 rounded-lg bg-blue-600 flex items-center justify-center">
              <Lightbulb className="w-4 h-4 text-white" />
            </div>
            <span className="font-bold text-gray-900">Idea Pipeline</span>
          </div>
          <div className="flex items-center gap-3">
            <span className="text-sm text-gray-500">
              {user.full_name}
              <span className="ml-1.5 text-xs bg-gray-100 text-gray-600 px-2 py-0.5 rounded-full capitalize">
                {user.role}
              </span>
            </span>
            <button
              onClick={() => { logout(); router.push("/login"); }}
              className="p-2 text-gray-400 hover:text-gray-600 rounded-lg hover:bg-gray-100"
            >
              <LogOut className="w-4 h-4" />
            </button>
          </div>
        </div>
      </header>

      {/* Main */}
      <main className="max-w-4xl mx-auto px-4 py-8">
        <div className="flex items-center justify-between mb-6">
          <div>
            <h1 className="text-2xl font-bold text-gray-900">Ideas</h1>
            <p className="text-sm text-gray-500 mt-0.5">
              {data ? `${data.total} idea${data.total !== 1 ? "s" : ""}` : "Loading..."}
            </p>
          </div>
          <Link
            href="/ideas/new"
            className="inline-flex items-center gap-2 px-4 py-2 bg-blue-600 text-white text-sm font-medium rounded-lg hover:bg-blue-700 transition-colors"
          >
            <Plus className="w-4 h-4" />
            New Idea
          </Link>
        </div>

        {isLoading && (
          <div className="flex justify-center py-16">
            <Loader2 className="w-6 h-6 animate-spin text-blue-500" />
          </div>
        )}

        {error && (
          <div className="bg-red-50 border border-red-200 text-red-700 rounded-xl p-4 text-sm">
            {error.message}
          </div>
        )}

        {data && data.items.length === 0 && (
          <div className="text-center py-16">
            <Lightbulb className="w-12 h-12 text-gray-200 mx-auto mb-3" />
            <p className="text-gray-400">No ideas yet. Submit your first idea!</p>
            <Link
              href="/ideas/new"
              className="inline-flex items-center gap-2 mt-4 px-4 py-2 bg-blue-600 text-white text-sm font-medium rounded-lg hover:bg-blue-700"
            >
              <Plus className="w-4 h-4" /> Submit an Idea
            </Link>
          </div>
        )}

        <div className="space-y-3">
          {data?.items.map((idea) => <IdeaCard key={idea.id} idea={idea} />)}
        </div>
      </main>
    </div>
  );
}
