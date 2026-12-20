import type { Metadata } from "next";
import Link from "next/link";
import { ArrowLeft, Shield } from "lucide-react";

export const metadata: Metadata = {
  title: "Datenschutzerklärung",
  description: "Informationen zur Verarbeitung personenbezogener Daten gemäß DSGVO.",
};

export default function DatenschutzPage() {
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
          <Shield className="h-5 w-5 text-cyan-400" />
          <h1 className="text-2xl sm:text-3xl font-semibold tracking-tight text-white">
            Datenschutzerklärung
          </h1>
        </div>
        <p className="mt-2 text-xs text-slate-400">
          Informationen gemäß Art. 13 DSGVO für die Demo-Anwendung „Idea-to-Venture Agent Pipeline“.
        </p>

        <div className="mt-8 space-y-6 text-sm leading-relaxed text-slate-300">
          <section className="rounded-2xl border border-slate-800/90 bg-slate-900/50 p-5 space-y-2">
            <h2 className="text-base font-semibold text-white">1. Verantwortlicher</h2>
            <p>
              [NAME]
              <br />
              [ADDRESS]
              <br />
              E-Mail: <span className="font-mono text-slate-200">[EMAIL]</span>
            </p>
          </section>

          <section className="rounded-2xl border border-slate-800/90 bg-slate-900/50 p-5 space-y-2.5">
            <h2 className="text-base font-semibold text-white">
              2. Verarbeitete Datenkategorien &amp; Zwecke
            </h2>
            <ul className="list-disc pl-5 space-y-1.5 text-slate-300">
              <li>
                <strong className="text-white">Eingereichte Ideentexte:</strong> Wenn Sie einen
                Live-Durchlauf starten, wird der eingegebene Text durch die Multi-Agenten-Pipeline
                analysiert und vorab auf Prompt-Injections geprüft. Bitte geben Sie keine
                personenbezogenen oder vertraulichen Daten ein.
              </li>
              <li>
                <strong className="text-white">IP-Adresse:</strong> Wird für die Ratenbegrenzung
                (z. B. maximal 5 Gast-Sitzungen pro Stunde und 2 Live-Durchläufe pro Tag) sowie zur
                Bot-Abwehr über Cloudflare Turnstile verarbeitet (Art. 6 Abs. 1 lit. f DSGVO –
                berechtigtes Interesse am Schutz vor Missbrauch).
              </li>
              <li>
                <strong className="text-white">Guardrail-Protokolle (guardrail_events):</strong>{" "}
                Speichern ausschließlich einen kryptografischen HMAC-SHA256-Hash des Textes, eine
                heuristische Sprachkennzeichnung, den Klassifikations-Score, den Schwellenwert (
                <span className="font-mono">tau</span>), die Modellvariante, die Entscheidung und
                die Latenz — niemals den Klartext.
              </li>
              <li>
                <strong className="text-white">Beispiel-Durchläufe (Sample runs):</strong> Sind
                vorberechnet und lösen keine externen LLM-Anfragen aus.
              </li>
            </ul>
          </section>

          <section className="rounded-2xl border border-slate-800/90 bg-slate-900/50 p-5 space-y-2.5">
            <h2 className="text-base font-semibold text-white">
              3. Empfänger &amp; eingesetzte Dienstleister
            </h2>
            <ul className="list-disc pl-5 space-y-1.5 text-slate-300">
              <li>
                <strong className="text-white">Hetzner Online GmbH:</strong> Hosting der
                Anwendung, PostgreSQL-Datenbank und Redis-Instanz.
              </li>
              <li>
                <strong className="text-white">Hugging Face (Hugging Face Spaces):</strong>{" "}
                Betrieb unseres ONNX-INT8-Guardrail-Dienstes zur Prüfung eingereichter Texte.
              </li>
              <li>
                <strong className="text-white">
                  LLM-Anbieter (Groq, OpenRouter, Cloudflare Workers AI, Google Gemini):
                </strong>{" "}
                Verarbeitung eingereichter Ideentexte bei Live-Durchläufen (Fallback-Kette). Dabei
                kann eine Übermittlung in Drittländer (insbesondere USA) stattfinden.
              </li>
              <li>
                <strong className="text-white">Cloudflare (Cloudflare Turnstile):</strong>{" "}
                Bot-Schutz bei Live-Durchläufen; verarbeitet insbesondere die IP-Adresse und
                technische Browser-Signale.
              </li>
            </ul>
          </section>

          <section className="rounded-2xl border border-slate-800/90 bg-slate-900/50 p-5 space-y-2">
            <h2 className="text-base font-semibold text-white">
              4. Speicherdauer &amp; automatische Löschung
            </h2>
            <p>
              Gastkonten laufen automatisch nach <strong className="text-white">7 Tagen</strong> ab.
              Ein Hintergrunddienst läuft <strong className="text-white">alle 6 Stunden</strong> und
              löscht abgelaufene Gastdaten vollständig — einschließlich Ideen, Stufenläufen,
              LLM-Protokollen, Guardrail-Ereignissen und LangGraph-Checkpoints.
            </p>
          </section>

          <section className="rounded-2xl border border-slate-800/90 bg-slate-900/50 p-5 space-y-2">
            <h2 className="text-base font-semibold text-white">5. Ihre Rechte</h2>
            <p>
              Sie haben nach der DSGVO das Recht auf Auskunft (Art. 15), Berichtigung (Art. 16),
              Löschung (Art. 17), Einschränkung der Verarbeitung (Art. 18), Datenübertragbarkeit
              (Art. 20) sowie Widerspruch gegen die Verarbeitung (Art. 21). Zudem besteht ein
              Beschwerderecht bei einer zuständigen Datenschutz-Aufsichtsbehörde (Art. 77 DSGVO).
            </p>
            <p className="text-xs text-slate-400">
              Kontakt für Datenschutzanfragen:{" "}
              <span className="font-mono text-slate-200">[EMAIL]</span>
            </p>
          </section>
        </div>

        <footer className="mt-12 flex flex-wrap items-center justify-between gap-4 border-t border-slate-800/80 pt-6 text-xs text-slate-500">
          <span>Idea-to-Venture Agent Pipeline</span>
          <div className="flex gap-4">
            <Link href="/" className="hover:text-slate-300 transition-colors">
              Startseite
            </Link>
            <Link href="/impressum" className="hover:text-slate-300 transition-colors">
              Impressum
            </Link>
          </div>
        </footer>
      </main>
    </div>
  );
}
