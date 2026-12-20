"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { useAuth } from "@/contexts/AuthContext";
import { getDemoStatus } from "@/lib/api";
import { Lightbulb, LogOut, Shield, Plus } from "lucide-react";

type AppHeaderProps = {
  maxWidth?: "2xl" | "4xl" | "5xl";
};

const WIDTH_CLASS: Record<NonNullable<AppHeaderProps["maxWidth"]>, string> = {
  "2xl": "max-w-2xl",
  "4xl": "max-w-4xl",
  "5xl": "max-w-5xl",
};

export function AppHeader({ maxWidth = "4xl" }: AppHeaderProps) {
  const pathname = usePathname();
  const router = useRouter();
  const { user, logout } = useAuth();
  const { data: demo } = useQuery({
    queryKey: ["demo-status"],
    queryFn: getDemoStatus,
    staleTime: 60_000,
    refetchInterval: 60_000,
    refetchOnWindowFocus: false,
    retry: 1,
  });

  const navLink = (href: string, label: string) => {
    const active = pathname === href;
    return (
      <Link
        href={href}
        className={`rounded-lg px-2.5 py-1.5 text-xs font-medium transition-colors ${
          active
            ? "bg-slate-900 text-white"
            : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
        }`}
      >
        {label}
      </Link>
    );
  };

  return (
    <header className="sticky top-0 z-20 border-b border-slate-200/80 bg-white/85 backdrop-blur-md">
      <div
        className={`${WIDTH_CLASS[maxWidth]} mx-auto flex flex-wrap items-center justify-between gap-3 px-4 py-3`}
      >
        <div className="flex items-center gap-3 min-w-0">
          <Link href="/" className="flex items-center gap-2 group shrink-0">
            <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-slate-900 to-cyan-700 flex items-center justify-center shadow-sm group-hover:scale-[1.03] transition-transform">
              <Lightbulb className="w-4 h-4 text-cyan-300" />
            </div>
            <span className="font-semibold tracking-tight text-slate-900 text-sm">
              Idea-to-Venture
            </span>
          </Link>

          {demo?.guardrail_status && demo.guardrail_status !== "disabled" && (
            <span
              className={`hidden md:inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium border ${
                demo.guardrail_status === "ready"
                  ? "bg-emerald-50 text-emerald-700 border-emerald-200"
                  : "bg-amber-50 text-amber-800 border-amber-200"
              }`}
              title={demo.guardrail_message || "ONNX INT8 prompt-injection guardrail"}
            >
              <Shield className="w-3 h-3" />
              {demo.guardrail_status === "ready" ? "Guardrail ready" : "Guardrail warming up"}
            </span>
          )}
        </div>

        <nav className="flex flex-wrap items-center gap-1.5">
          {navLink("/examples", "Examples")}
          {user && !user.is_guest && navLink("/ideas", "My Ideas")}
          <Link
            href="/ideas/new"
            className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-xs font-medium transition-colors ${
              pathname === "/ideas/new"
                ? "bg-cyan-600 text-white shadow-sm"
                : "bg-cyan-50 text-cyan-800 border border-cyan-200 hover:bg-cyan-100"
            }`}
          >
            <Plus className="w-3.5 h-3.5" />
            Run live
          </Link>

          {user ? (
            <div className="flex items-center gap-1.5 pl-1.5 ml-1 border-l border-slate-200">
              <span className="hidden sm:inline-flex items-center gap-1.5 text-xs text-slate-600">
                <span className="max-w-[110px] truncate">{user.is_guest ? "Guest" : user.full_name}</span>
                <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-slate-600">
                  {user.is_guest ? "guest" : user.role}
                </span>
              </span>
              {user.is_guest ? (
                <Link
                  href="/login"
                  className="rounded-lg px-2 py-1.5 text-xs text-slate-500 hover:bg-slate-100 hover:text-slate-900"
                >
                  Sign in
                </Link>
              ) : (
                <button
                  type="button"
                  onClick={() => {
                    logout();
                    router.push("/login");
                  }}
                  title="Sign out"
                  aria-label="Sign out"
                  className="p-1.5 text-slate-400 hover:text-slate-700 rounded-lg hover:bg-slate-100 transition-colors"
                >
                  <LogOut className="w-4 h-4" />
                </button>
              )}
            </div>
          ) : (
            navLink("/login", "Sign in")
          )}
        </nav>
      </div>
    </header>
  );
}
