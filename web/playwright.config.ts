import { defineConfig, devices } from "@playwright/test";

// End-to-end tests run the real Next.js app; the BuildSphere API is replaced by deterministic responses captured
// from the real backend (src/test/fixtures/api), intercepted at the browser's /api/bs boundary. No backend, no LLM,
// no cloud credentials are needed.
export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: { baseURL: "http://127.0.0.1:3100", trace: "retain-on-failure" },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"] } },
    { name: "mobile", use: { ...devices["Pixel 7"] } },
  ],
  webServer: {
    command: "npm run start -- -p 3100 -H 127.0.0.1",
    url: "http://127.0.0.1:3100/api/session",
    reuseExistingServer: !process.env.CI,
    timeout: 120_000,
    env: {
      BUILDSPHERE_API_URL: "http://127.0.0.1:9", // unreachable on purpose: every API call is intercepted
      BUILDSPHERE_API_KEY: "e2e-placeholder-not-a-secret",
      BUILDSPHERE_AUTH_MODE: "development",
      BUILDSPHERE_ALLOW_DEV_IDENTITY: "true",
    },
  },
});
