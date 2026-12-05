import { defineConfig, devices } from "@playwright/test";

// LIVE end-to-end (Phase 11): the real production build against a REAL BuildSphere backend (the compose stack in CI:
// real API, PostgreSQL, migrations and Boom worker; deterministic fake LLM/sandbox/delivery providers, no keys).
// Nothing is intercepted: every request goes browser -> Next.js proxy -> API -> database.
//
//   LIVE_API_URL=http://127.0.0.1:18000 LIVE_API_KEY=<the stack's test key> npx playwright test -c playwright.live.config.ts
const apiUrl = process.env.LIVE_API_URL ?? "http://127.0.0.1:18000";
const apiKey = process.env.LIVE_API_KEY ?? "";

export default defineConfig({
  testDir: "./e2e-live",
  timeout: 90_000,
  retries: 0,
  workers: 1,
  reporter: process.env.CI ? [["list"], ["html", { open: "never", outputFolder: "playwright-report-live" }]] : "list",
  use: { baseURL: "http://127.0.0.1:3200", trace: "retain-on-failure" },
  projects: [{ name: "desktop", use: { ...devices["Desktop Chrome"] } }],
  webServer: {
    command: "npm run start -- -p 3200 -H 127.0.0.1",
    url: "http://127.0.0.1:3200/api/session",
    reuseExistingServer: false,
    timeout: 120_000,
    env: {
      BUILDSPHERE_API_URL: apiUrl,
      BUILDSPHERE_API_KEY: apiKey,
      BUILDSPHERE_AUTH_MODE: "development",
      BUILDSPHERE_ALLOW_DEV_IDENTITY: "true",
    },
  },
});
