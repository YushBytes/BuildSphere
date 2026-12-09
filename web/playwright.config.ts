import { defineConfig, devices } from "@playwright/test";

const port = Number(process.env.BUILDSPHERE_E2E_PORT || 3100);
if (!Number.isInteger(port) || port < 1 || port > 65535) throw new Error("Invalid BuildSphere E2E port");
const baseURL = `http://127.0.0.1:${port}`;

// End-to-end tests run the real Next.js app; the BuildSphere API is replaced by deterministic responses captured
// from the real backend (src/test/fixtures/api), intercepted at the browser's /api/bs boundary. No backend, no LLM,
// no cloud credentials are needed.
export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: { baseURL, trace: "retain-on-failure" },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"] } },
    { name: "mobile", use: { ...devices["Pixel 7"] } },
  ],
  webServer: {
    command: `npm run start -- -p ${port} -H 127.0.0.1`,
    url: `${baseURL}/api/session`,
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
