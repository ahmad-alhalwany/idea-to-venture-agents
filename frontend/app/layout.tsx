import type { Metadata, Viewport } from "next";
import Link from "next/link";
import { Geist, Geist_Mono } from "next/font/google";
import "./globals.css";
import { Providers } from "./providers";

const geistSans = Geist({
  subsets: ["latin"],
  variable: "--font-geist-sans",
  display: "swap",
});

const geistMono = Geist_Mono({
  subsets: ["latin"],
  variable: "--font-geist-mono",
  display: "swap",
});

export const metadata: Metadata = {
  title: {
    default: "Idea-to-Venture — Multi-Agent Pipeline",
    template: "%s | Idea-to-Venture",
  },
  description:
    "Multi-agent venture evaluation pipeline with LangGraph HITL approval gates, PostgreSQL RLS, audit hash chain, and ONNX INT8 prompt-injection screening.",
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  themeColor: "#070c17",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    // suppressHydrationWarning: browser extensions (Grammarly, etc.) inject
    // attributes onto <html> before React hydrates — not an app bug.
    <html lang="en" className={`${geistSans.variable} ${geistMono.variable}`} suppressHydrationWarning>
      <body
        className="font-sans antialiased bg-slate-50 text-slate-900 min-h-screen flex flex-col selection:bg-cyan-500/20 selection:text-cyan-950"
        suppressHydrationWarning
      >
        <Providers>
          <div className="flex-1 flex flex-col">{children}</div>
          <footer className="border-t border-slate-800/80 bg-[#070c17] text-slate-400">
            <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-5 py-5 text-xs">
              <span>Idea-to-Venture Agent Pipeline</span>
              <nav aria-label="Rechtliches und Links" className="flex flex-wrap gap-4">
                <Link href="/impressum" className="hover:text-slate-200 transition-colors">
                  Impressum
                </Link>
                <Link href="/datenschutz" className="hover:text-slate-200 transition-colors">
                  Datenschutz
                </Link>
                <a
                  href="https://portfolio-xi-opal-35.vercel.app"
                  target="_blank"
                  rel="noreferrer"
                  className="hover:text-slate-200 transition-colors"
                >
                  Portfolio
                </a>
                <a
                  href="https://github.com/ahmad-alhalwany/eu-guardrail-slm"
                  target="_blank"
                  rel="noreferrer"
                  className="hover:text-slate-200 transition-colors"
                >
                  eu-guardrail-slm
                </a>
              </nav>
            </div>
          </footer>
        </Providers>
      </body>
    </html>
  );
}
