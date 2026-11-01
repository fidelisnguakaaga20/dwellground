import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./tests/e2e",
  outputDir: "../.cache/playwright-results",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: "list",
  timeout: 30_000,
  use: {
    baseURL: "http://127.0.0.1:3000",
    browserName: "chromium",
    channel: process.env.PLAYWRIGHT_CHANNEL ?? "msedge",
    headless: true,
    viewport: { width: 390, height: 844 },
    locale: "en-NG",
    timezoneId: "Africa/Lagos",
    // Guarded synthetic runs only; retain diagnostics for failures, never user profiles.
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    video: "off",
  },
});
