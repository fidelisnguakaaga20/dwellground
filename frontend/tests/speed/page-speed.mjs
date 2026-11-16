// Page-load speed for the main public pages (SRS 40, defect D5, decision 182).
//
// Measures Largest Contentful Paint (LCP) the way Lighthouse's "DevTools"
// mobile throttling does, against an already running production build:
//   - Slow 4G: 562.5 ms request latency, 1474.56 Kbps down, 675 Kbps up
//     (Lighthouse's mobileSlow4G: 150 ms RTT and 1.6 Mbps, adjusted for
//     request-level throttling by x3.75 latency and x0.9 throughput);
//   - phone CPU: 4x slowdown;
//   - 360 x 800 screen at 2x density, touch, mobile browser;
//   - every load cold: new browser context, HTTP cache disabled, no service worker.
// Each page is loaded RUNS times; the report gives p75 (nearest rank), median and
// worst, and compares p75 with the 2.5 s target. Laptop figures, not a real server.
//
// Usage (from the repository root, with `scripts/rehearsal.py start` running):
//   node frontend/tests/speed/page-speed.mjs [runs]
// Writes .cache/page-speed/<time>.json. Synthetic data only; prints no page text.

import { chromium } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { mkdirSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ORIGIN = "http://127.0.0.1:3000";
const TARGET_MS = 2500;
const RUNS = Number.parseInt(process.argv[2] ?? "10", 10);
const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../..");
// The installed, isolated headless Edge (Chromium) the browser check uses; no
// user profile is opened (scripts/browser_check.py, playwright.config.ts).
const CHANNEL = process.env.PLAYWRIGHT_CHANNEL ?? "msedge";
const PROFILE = {
  name: "Lighthouse mobile Slow 4G (DevTools throttling), 4x CPU, 360x800",
  latency_ms: 562.5,
  download_kbps: 1474.56,
  upload_kbps: 675,
  cpu_slowdown: 4,
  viewport: { width: 360, height: 800 },
  device_scale_factor: 2,
  browser: "headless Microsoft Edge (Chromium)",
};
const USER_AGENT = "Mozilla/5.0 (Linux; Android 11; moto g power (2022)) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36";

if (!Number.isInteger(RUNS) || RUNS < 3 || RUNS > 50) {
  console.error("Runs must be a whole number from 3 to 50.");
  process.exit(2);
}

async function json(url) {
  const response = await fetch(url, { headers: { Accept: "application/json" } });
  if (!response.ok) throw new Error(`${new URL(url).pathname} answered ${response.status}`);
  return response.json();
}

async function pages() {
  let listings;
  try {
    listings = await json(`${ORIGIN}/api/v1/listings`);
  } catch {
    console.error("The website is not answering on 127.0.0.1:3000. Start it first: python scripts/rehearsal.py start");
    process.exit(2);
  }
  if (!listings.items?.length) {
    console.error("No published listings. Seed made-up data first: python scripts/load_test.py seed --listings 20 --tenants 20");
    process.exit(2);
  }
  const chosen = [
    { name: "Home", path: "/" },
    { name: "Search (Rent)", path: "/listings" },
    { name: "Listing page", path: `/listings/${listings.items[0].id}` },
    { name: "Areas", path: "/areas" },
  ];
  const areas = await json(`${ORIGIN}/api/v1/areas`).catch(() => ({ items: [] }));
  if (areas.items?.length) chosen.push({ name: "Area guide", path: `/areas/${areas.items[0].id}` });
  return chosen;
}

const observer = () => {
  window.__speed = { lcp: null, element: null, fcp: null };
  new PerformanceObserver((list) => {
    const entries = list.getEntries();
    const last = entries[entries.length - 1];
    window.__speed.lcp = last.startTime;
    window.__speed.element = last.url ? "image" : (last.element?.tagName.toLowerCase() ?? "unknown");
  }).observe({ type: "largest-contentful-paint", buffered: true });
  new PerformanceObserver((list) => {
    for (const entry of list.getEntries()) if (entry.name === "first-contentful-paint") window.__speed.fcp = entry.startTime;
  }).observe({ type: "paint", buffered: true });
};

async function once(browser, route) {
  const context = await browser.newContext({
    viewport: PROFILE.viewport,
    deviceScaleFactor: PROFILE.device_scale_factor,
    isMobile: true,
    hasTouch: true,
    userAgent: USER_AGENT,
    serviceWorkers: "block",
  });
  try {
    const page = await context.newPage();
    const cdp = await context.newCDPSession(page);
    await cdp.send("Network.enable");
    await cdp.send("Network.setCacheDisabled", { cacheDisabled: true });
    await cdp.send("Network.emulateNetworkConditions", {
      offline: false,
      latency: PROFILE.latency_ms,
      downloadThroughput: (PROFILE.download_kbps * 1024) / 8,
      uploadThroughput: (PROFILE.upload_kbps * 1024) / 8,
    });
    await cdp.send("Emulation.setCPUThrottlingRate", { rate: PROFILE.cpu_slowdown });
    await page.addInitScript(observer);
    await page.goto(ORIGIN + route, { waitUntil: "load", timeout: 120_000 });
    // Settled: no "Loading…"/"Checking…" text and no new LCP candidate for 3 s.
    let last = null;
    let steady = 0;
    for (let waited = 0; waited < 60_000 && steady < 3_000; waited += 500) {
      await page.waitForTimeout(500);
      const loading = await page.getByText(/^(Loading|Checking)\b.*…$/).count();
      const lcp = await page.evaluate(() => window.__speed.lcp);
      steady = !loading && lcp !== null && lcp === last ? steady + 500 : 0;
      last = lcp;
    }
    const speed = await page.evaluate(() => window.__speed);
    if (speed.lcp === null) throw new Error(`no LCP recorded for ${route}`);
    return { lcp_ms: Math.round(speed.lcp), fcp_ms: speed.fcp === null ? null : Math.round(speed.fcp), element: speed.element };
  } finally {
    await context.close();
  }
}

function nearestRank(sorted, fraction) {
  return sorted[Math.max(0, Math.ceil(fraction * sorted.length) - 1)];
}

const targets = await pages();
const browser = await chromium.launch({ channel: CHANNEL });
const results = [];
try {
  await once(browser, "/"); // warm the server once; not counted
  for (const target of targets) {
    const runs = [];
    for (let run = 0; run < RUNS; run += 1) runs.push(await once(browser, target.path));
    const sorted = runs.map((run) => run.lcp_ms).sort((a, b) => a - b);
    const p75 = nearestRank(sorted, 0.75);
    const elements = [...new Set(runs.map((run) => run.element))].join(", ");
    results.push({ page: target.name, runs, lcp_p75_ms: p75, lcp_median_ms: nearestRank(sorted, 0.5), lcp_worst_ms: sorted[sorted.length - 1], lcp_element: elements, meets_target: p75 <= TARGET_MS });
    console.log(`${target.name.padEnd(14)} LCP p75 ${(p75 / 1000).toFixed(2)} s  median ${(nearestRank(sorted, 0.5) / 1000).toFixed(2)} s  worst ${(sorted[sorted.length - 1] / 1000).toFixed(2)} s  (${elements})  ${p75 <= TARGET_MS ? "meets" : "MISSES"} 2.5 s`);
  }
} finally {
  await browser.close();
}

let commit = "unknown";
try { commit = execFileSync("git", ["rev-parse", "--short", "HEAD"], { cwd: ROOT, encoding: "utf8" }).trim(); } catch { /* not a checkout */ }
const stamp = new Date().toISOString().replace(/[-:]/g, "").replace(/\.\d+Z$/, "Z");
const folder = path.join(ROOT, ".cache", "page-speed");
mkdirSync(folder, { recursive: true });
const file = path.join(folder, `${stamp}.json`);
writeFileSync(file, JSON.stringify({ measured_at: stamp, commit, runs_per_page: RUNS, target_ms: TARGET_MS, profile: PROFILE, results }, null, 2));
console.log(`Report: ${path.relative(ROOT, file)}`);
process.exit(results.every((result) => result.meets_target) ? 0 : 1);
