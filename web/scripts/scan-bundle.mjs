#!/usr/bin/env node
/**
 * Client-bundle secret scan (Phase 11). Run after `next build`.
 *
 * Everything under .next/static is downloadable by any browser. This fails if a client asset contains:
 * - server-only code: reads of the server's environment (API key, identity variables) or the API-key header, which
 *   would mean the proxy or identity adapter was bundled for the browser (help text that merely names a variable is
 *   fine: it carries no value);
 * - the configured API key value itself (when BUILDSPHERE_API_KEY is set during the scan);
 * - credential-shaped strings (Google API keys, GitHub tokens, OpenAI-style keys, private keys).
 *
 * The proxy and identity adapter live in server-only modules; this proves the build kept them there.
 */
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";

const ROOT = join(process.cwd(), ".next", "static");
const SERVER_CODE = [
  ["server environment read", /process\.env\.BUILDSPHERE_(?:API_KEY|API_URL|DEV_USER_ID|ALLOW_DEV_IDENTITY|AUTH_MODE)/],
  ["server environment read", /process\.env\[["']BUILDSPHERE_/],
  ["API key header", /["']x-api-key["']/i],
];
const PATTERNS = [
  ["Google API key", /AIza[0-9A-Za-z_-]{35}/],
  ["GitHub token", /\b(?:ghp|gho|ghs|ghu|github_pat)_[A-Za-z0-9_]{20,}/],
  ["Private key", /-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----/],
  ["OpenAI-style key", /\bsk-[A-Za-z0-9]{32,}/],
];

function* files(dir) {
  for (const name of readdirSync(dir)) {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) yield* files(path);
    else if (/\.(js|mjs|css|json|html|txt|map)$/.test(name)) yield path;
  }
}

let scanned = 0;
const problems = [];
const keyValue = process.env.BUILDSPHERE_API_KEY;
try {
  statSync(ROOT);
} catch {
  console.error(`No build output at ${ROOT}; run "npm run build" first.`);
  process.exit(2);
}
for (const path of files(ROOT)) {
  scanned += 1;
  const text = readFileSync(path, "utf8");
  const where = relative(process.cwd(), path);
  for (const [label, re] of SERVER_CODE) if (re.test(text)) problems.push(`${where}: contains server-only code (${label})`);
  if (keyValue && keyValue.length >= 8 && text.includes(keyValue)) problems.push(`${where}: contains the configured API key value`);
  for (const [label, re] of PATTERNS) if (re.test(text)) problems.push(`${where}: contains a ${label}`);
}
if (scanned === 0) {
  console.error("No client assets were found to scan.");
  process.exit(2);
}
if (problems.length) {
  console.error(`Client bundle secret scan FAILED (${problems.length}):\n${problems.join("\n")}`);
  process.exit(1);
}
console.log(`Client bundle secret scan passed: ${scanned} client assets, no server-only code, key values or credentials.`);
