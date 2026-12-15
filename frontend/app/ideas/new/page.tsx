"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { createIdea, getDemoStatus } from "@/lib/api";
import { useAuth } from "@/contexts/AuthContext";
import Link from "next/link";
import { ArrowLeft, Loader2, Lightbulb } from "lucide-react";

type TurnstileApi = {
  render: (
    el: HTMLElement,
    opts: {
      sitekey: string;
      callback: (token: string) => void;
      "expired-callback": () => void;
      "error-callback": () => void;
    }
  ) => string;
  remove: (id: string) => void;
  reset: (id: string) => void;
};

declare global {
  interface Window {
    turnstile?: TurnstileApi;
  }
}

function friendlySubmitError(err: unknown): string {
  const raw = err instanceof Error ? err.message : "Failed to create idea";
  if (/turnstile/i.test(raw)) {
    return "The human check expired or failed. Complete it again, then submit.";
  }
  return raw;
}

function TurnstileWidget({
  siteKey,
  onToken,
  resetKey,
}: {
  siteKey: string;
  onToken: (token: string) => void;
  resetKey: number;
}) {
  const host = useRef<HTMLDivElement>(null);
  const widgetId = useRef<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    const render = () => {
      if (cancelled || !host.current || !window.turnstile) return;
      if (widgetId.current) {
        window.turnstile.remove(widgetId.current);
        widgetId.current = null;
      }
      widgetId.current = window.turnstile.render(host.current, {
        sitekey: siteKey,
        callback: (token) => onToken(token),
        "expired-callback": () => onToken(""),
        "error-callback": () => onToken(""),
      });
    };
    if (window.turnstile) {
      render();
    } else {
      const existing = document.querySelector<HTMLScriptElement>(
        "script[data-turnstile]"
      );
      if (existing) {
        existing.addEventListener("load", render);
      } else {
        const script = document.createElement("script");
        script.src = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";
        script.async = true;
        script.dataset.turnstile = "1";
        script.onload = () => render();
        document.head.appendChild(script);
      }
    }
    return () => {
      cancelled = true;
      if (widgetId.current && window.turnstile) {
        window.turnstile.remove(widgetId.current);
        widgetId.current = null;
      }
    };
  }, [siteKey, onToken, resetKey]);

  return <div ref={host} className="min-h-[65px]" />;
}

export default function NewIdeaPage() {
  const router = useRouter();
  const qc = useQueryClient();
  const { user, loading: authLoading, ensureGuest } = useAuth();
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [turnstileToken, setTurnstileToken] = useState("");
  const [formError, setFormError] = useState<string | null>(null);
  const [widgetReset, setWidgetReset] = useState(0);
  const onTurnstile = useRef((token: string) => setTurnstileToken(token));
  onTurnstile.current = (token: string) => setTurnstileToken(token);
  const handleToken = useRef((token: string) => onTurnstile.current(token)).current;

  useEffect(() => {
    if (authLoading || user) return;
    ensureGuest().catch(() => undefined);
  }, [authLoading, user, ensureGuest]);

  const { data: demo } = useQuery({
    queryKey: ["demo-status"],
    queryFn: getDemoStatus,
  });

  const { mutate, isPending } = useMutation({
    mutationFn: createIdea,
    onSuccess: (idea) => {
      qc.invalidateQueries({ queryKey: ["ideas"] });
      router.push(`/ideas/${idea.id}`);
    },
    onError: (err) => {
      setFormError(friendlySubmitError(err));
      setTurnstileToken("");
      setWidgetReset((n) => n + 1);
    },
  });

  const siteKey = (demo?.turnstile_site_key ?? "").trim();

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (demo?.examples_only) return;
    if (siteKey && !turnstileToken) {
      setFormError("Complete the human check before submitting.");
      return;
    }
    setFormError(null);
    mutate({
      title,
      description,
      ...(siteKey ? { turnstile_token: turnstileToken } : {}),
    });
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

              {siteKey && (
                <TurnstileWidget
                  siteKey={siteKey}
                  onToken={handleToken}
                  resetKey={widgetReset}
                />
              )}

              <p className="text-xs text-gray-500 bg-gray-50 rounded-lg px-3 py-2">
                Privacy: inputs may be sent to Groq / Gemini / OpenRouter / Cloudflare.
                Guest data is deleted after 7 days. Guardrail statistics keep a hash of
                the text, not the text. Limit: {demo?.guest_runs_per_day ?? 2} run(s)/day.
              </p>

              {formError && (
                <p className="text-sm text-red-600">{formError}</p>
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
