import type { Metadata } from "next";
import Link from "next/link";
import { ArrowLeft, FileText } from "lucide-react";

export const metadata: Metadata = {
  title: "Impressum",
  description: "Angaben gemäß § 5 DDG.",
};

export default function ImpressumPage() {
  return (
    <div className="min-h-screen bg-[#070c17] text-slate-100">
      <main className="mx-auto max-w-3xl px-5 py-10 sm:py-14">
        <Link
          href="/"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-cyan-300 hover:text-cyan-200 transition-colors"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Zurück zur Startseite
        </Link>

        <div className="mt-6 flex items-center gap-2.5">
          <FileText className="h-5 w-5 text-cyan-400" />
          <h1 className="text-2xl sm:text-3xl font-semibold tracking-tight text-white">
            Impressum
          </h1>
        </div>

        <div className="mt-8 space-y-6 text-sm leading-relaxed text-slate-300">
          <section className="rounded-2xl border border-slate-800/90 bg-slate-900/50 p-5 space-y-2">
            <h2 className="text-base font-semibold text-white">Angaben gemäß § 5 DDG</h2>
            <p>
              [NAME]
              <br />
              [ADDRESS]
            </p>
          </section>

          <section className="rounded-2xl border border-slate-800/90 bg-slate-900/50 p-5 space-y-2">
            <h2 className="text-base font-semibold text-white">Kontakt</h2>
            <p>
              E-Mail: <span className="font-mono text-slate-200">[EMAIL]</span>
            </p>
          </section>

          <section className="rounded-2xl border border-slate-800/90 bg-slate-900/50 p-5 space-y-2">
            <h2 className="text-base font-semibold text-white">
              Verantwortlich für den Inhalt nach § 18 Abs. 2 MStV
            </h2>
            <p>
              [NAME]
              <br />
              [ADDRESS]
            </p>
          </section>

          <section className="rounded-2xl border border-slate-800/90 bg-slate-900/50 p-5 space-y-2 text-xs text-slate-400">
            <p>
              Diese Website dient als nicht-kommerzielles Forschungs- und Demonstrationsprojekt
              (Idea-to-Venture Agent Pipeline).
            </p>
          </section>
        </div>

        <footer className="mt-12 flex flex-wrap items-center justify-between gap-4 border-t border-slate-800/80 pt-6 text-xs text-slate-500">
          <span>Idea-to-Venture Agent Pipeline</span>
          <div className="flex gap-4">
            <Link href="/" className="hover:text-slate-300 transition-colors">
              Startseite
            </Link>
            <Link href="/datenschutz" className="hover:text-slate-300 transition-colors">
              Datenschutz
            </Link>
          </div>
        </footer>
      </main>
    </div>
  );
}
