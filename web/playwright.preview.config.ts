import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e-preview",
  timeout: 120_000,
  workers: 1,
  reporter: "list",
  outputDir: "test-results-preview/traces",
  use: { baseURL: "http://127.0.0.1:3200", trace: "retain-on-failure" },
  webServer: {
    command: "npm run start -- -p 3200 -H 127.0.0.1",
    url: "http://127.0.0.1:3200/api/session",
    timeout: 60_000,
    env: {
      BUILDSPHERE_API_URL: "http://127.0.0.1:18000",
      BUILDSPHERE_API_KEY: "smoke-test-api-key",
      BUILDSPHERE_AUTH_MODE: "development",
      BUILDSPHERE_ALLOW_DEV_IDENTITY: "true",
    },
  },
});
