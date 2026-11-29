import type { Metadata } from "next";
import { Geist } from "next/font/google";
import "./globals.css";
import { Providers } from "./providers";

const geist = Geist({ subsets: ["latin"] });

export const metadata: Metadata = {
  title: "Idea-to-Venture Pipeline",
  description: "AI-powered idea evaluation and venture development",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    // suppressHydrationWarning: browser extensions (Grammarly, etc.) inject
    // attributes onto <html> before React hydrates — not an app bug.
    <html lang="en" suppressHydrationWarning>
      <body className={`${geist.className} bg-gray-50 min-h-screen`} suppressHydrationWarning>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
