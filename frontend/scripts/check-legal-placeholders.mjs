import { readFileSync } from "node:fs";
import { resolve } from "node:path";

const LEGAL_FILES = [
  "app/impressum/page.tsx",
  "app/datenschutz/page.tsx",
];

const PLACEHOLDERS = ["[NAME]", "[ADDRESS]", "[EMAIL]"];

if (process.env.ALLOW_LEGAL_PLACEHOLDERS === "1") {
  console.warn(
    "WARN: Skipping legal placeholder check (ALLOW_LEGAL_PLACEHOLDERS=1)."
  );
  process.exit(0);
}

const findings = [];

for (const relPath of LEGAL_FILES) {
  const fullPath = resolve(process.cwd(), relPath);
  const content = readFileSync(fullPath, "utf8");
  const found = PLACEHOLDERS.filter((token) => content.includes(token));
  if (found.length > 0) {
    findings.push({ relPath, found });
  }
}

if (findings.length > 0) {
  console.error(
    "ERROR: Production build blocked — unfilled legal placeholders remain:"
  );
  for (const { relPath, found } of findings) {
    console.error(`  - ${relPath}: ${found.join(", ")}`);
  }
  console.error(
    "Replace [NAME], [ADDRESS], and [EMAIL] in the legal pages before building for production."
  );
  process.exit(1);
}
