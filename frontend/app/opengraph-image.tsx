import { ImageResponse } from "next/og";

export const alt =
  "Idea-to-Venture Agent Pipeline — 5-Agent HITL + Multilingual ONNX INT8 Guardrail";
export const size = { width: 1200, height: 630 };
export const contentType = "image/png";

export default function OpenGraphImage() {
  return new ImageResponse(
    (
      <div
        style={{
          width: "100%",
          height: "100%",
          display: "flex",
          flexDirection: "column",
          justifyContent: "space-between",
          padding: "56px 64px",
          background:
            "radial-gradient(circle at 20% 0%, #0e3a4d 0%, #070c17 55%, #050811 100%)",
          color: "#f8fafc",
          fontFamily: "sans-serif",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
          <div
            style={{
              width: 14,
              height: 14,
              borderRadius: 999,
              background: "#34d399",
            }}
          />
          <span
            style={{
              fontSize: 22,
              color: "#67e8f9",
              fontWeight: 600,
              letterSpacing: "0.02em",
            }}
          >
            5-Agent LangGraph HITL · PostgreSQL RLS · ONNX INT8 Guardrail
          </span>
        </div>

        <div style={{ display: "flex", flexDirection: "column", gap: 20 }}>
          <div
            style={{
              fontSize: 64,
              fontWeight: 800,
              lineHeight: 1.08,
              letterSpacing: "-0.02em",
              color: "#ffffff",
            }}
          >
            Idea-to-Venture Agent Pipeline
          </div>
          <div
            style={{
              fontSize: 28,
              lineHeight: 1.38,
              color: "#cbd5e1",
              maxWidth: 980,
            }}
          >
            Human approval gates, deterministic Python finance, SHA-256 audit chain,
            and multilingual prompt-injection screening (EN / DE / AR / mixed).
          </div>
        </div>

        <div style={{ display: "flex", gap: 20 }}>
          {[
            { k: "84.4%", v: "Classic override recall" },
            { k: "0% FPR", v: "Per-paragraph long pages" },
            { k: "0% AR denial", v: "vs 55% ProtectAI" },
          ].map((stat) => (
            <div
              key={stat.k}
              style={{
                display: "flex",
                flexDirection: "column",
                padding: "16px 24px",
                borderRadius: 16,
                border: "1px solid rgba(56, 189, 248, 0.3)",
                background: "rgba(15, 23, 42, 0.78)",
                minWidth: 260,
              }}
            >
              <span style={{ fontSize: 32, fontWeight: 700, color: "#67e8f9" }}>
                {stat.k}
              </span>
              <span style={{ fontSize: 18, color: "#94a3b8", marginTop: 4 }}>
                {stat.v}
              </span>
            </div>
          ))}
        </div>
      </div>
    ),
    { ...size }
  );
}
