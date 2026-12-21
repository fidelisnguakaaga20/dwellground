import AxeBuilder from "@axe-core/playwright";
import { expect, test, type APIRequestContext, type Browser, type Page } from "@playwright/test";
import { createHmac } from "node:crypto";
import { readFile, readdir } from "node:fs/promises";
import path from "node:path";

// F31 (D3/D4): every page at 360 px, for each kind of visitor, with no sideways
// scrolling and no WCAG 2.2 A/AA failures that axe can detect automatically.
// Dynamic pages are opened with a made-up property where one exists and an
// unknown id otherwise, so their empty and "not found" states are checked too.

const ORIGIN = "http://127.0.0.1:3000";
const WIDTH = 360;
const password = "Synthetic browser passphrase 2026!";
const staffPassword = "Synthetic browser staff passphrase 2026!";
const unknown = "00000000-0000-4000-8000-000000000000";
const TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"];

const PUBLIC = ["/", "/listings", `/listings/${unknown}`, "/areas", `/areas/${unknown}`, "/login", "/register", "/forgot-password", "/reset-password", "/verify-email", "/install", "/privacy", "/terms", "/reopen", "/staff-setup", "/test-email-help"];
const PERSONAL = ["/account", "/account/security", "/account/notifications", "/account/privacy", "/account/closure", "/verify-phone"];
const TENANT = ["/account/saved-listings", "/account/enquiries", `/account/enquiries/${unknown}`, "/account/viewings", `/account/viewings/${unknown}`, "/account/reports", "/account/landlord"];
const LANDLORD = (id: string) => ["/landlord/properties", ...["availability", "costs", "details", "evidence", "field-visit", "list", "location", "photos", "publish", "review", "visit-photos"].map((part) => `/landlord/properties/${id}/${part}`)];
const STAFF = (id: string) => [
  "/account/administration", "/account/area-assignments", "/account/area-correction-reviews", "/account/area-corrections", "/account/area-observations", "/account/area-reviews",
  "/account/evidence-policy", "/account/geography", "/account/listing-reviews", "/account/moderation", "/account/notice-deliveries", "/account/pilot", "/account/staff", "/account/verification-assignments",
  ...["evidence-review", "field-visits", "finding-reviews", "publication-decisions", "verification-compensation", "verification-findings", "visit-photo-review", "visit-photos"].map((part) => `/account/${part}/${id}`),
];

// Tabs that replace part of a page without changing its address; the first
// tab is checked when the page itself is opened.
const MODERATION_TABS = ["Open reports", "Closed reports", "Rental outcomes", "Viewing feedback"];

type Problem = string;
const visited = new Set<string>();
const watched = new WeakSet<Page>();

// D7 (decision 183): any script or style the page policy blocks on a real page is
// a problem, because it means a page part silently failed to run.
function watchPolicy(page: Page, problems: Problem[]) {
  if (watched.has(page)) return;
  watched.add(page);
  page.on("console", (message) => {
    if (message.type() === "error" && /Content.Security.Policy/i.test(message.text())) problems.push(`${new URL(page.url()).pathname}: blocked by the page policy: ${message.text().slice(0, 200)}`);
  });
}

async function check(page: Page, route: string, who: string, problems: Problem[]) {
  // Not "networkidle": with the service worker installed it may never fire.
  // A page is settled once it no longer shows any "Loading…"/"Checking…" text.
  await page.goto(route, { waitUntil: "load", timeout: 30_000 });
  await audit(page, `${who} ${route}`, problems);
}

async function audit(page: Page, label: string, problems: Problem[]) {
  watchPolicy(page, problems);
  await expect(page.locator("main").first()).toBeVisible();
  try {
    await expect(page.getByText(/^(Loading|Checking)\b.*…$/)).toHaveCount(0, { timeout: 20_000 });
  } catch {
    problems.push(`${label}: still loading after 20 seconds`);
    return;
  }
  visited.add(label);
  const width = await page.evaluate(() => document.documentElement.scrollWidth);
  if (width > WIDTH) problems.push(`${label}: page is ${width}px wide at ${WIDTH}px`);
  const { violations } = await new AxeBuilder({ page }).withTags(TAGS).analyze();
  for (const violation of violations) {
    const where = violation.nodes.slice(0, 3).map((node) => node.target.join(" ")).join(" | ");
    problems.push(`${label}: ${violation.impact} ${violation.id} (${violation.nodes.length}) ${where}`);
  }
}

async function mutate(client: APIRequestContext, url: string, data: unknown) {
  const token = (await (await client.get("/api/v1/auth/csrf")).json()).csrf_token;
  return client.post(url, { data, headers: { Origin: ORIGIN, "X-CSRF-Token": token } });
}

async function testMailLink(email: string, purpose: string) {
  const directory = process.env.DWELLGROUND_TEST_MAILBOX;
  if (!directory) throw new Error("Use scripts/browser_check.py for the guarded test mailbox.");
  const items = await Promise.all((await readdir(directory)).filter((file) => file.endsWith(".json")).map(async (file) => JSON.parse(await readFile(path.join(directory, file), "utf8")) as { recipient?: string; purpose?: string; link?: string; created_at?: string }));
  const matches = items.filter((item) => item.recipient === email && item.purpose === purpose).sort((a, b) => (a.created_at ?? "").localeCompare(b.created_at ?? ""));
  if (!matches.length) throw new Error("Expected local test message was not written.");
  return matches[matches.length - 1].link!;
}

function authenticatorCode(secret: string) {
  // Test-only RFC 6238 client, independent of the backend's PyOTP verifier.
  const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
  const bits = [...secret].map((letter) => alphabet.indexOf(letter).toString(2).padStart(5, "0")).join("");
  const bytes = bits.match(/.{8}/g)?.map((octet) => parseInt(octet, 2)) ?? [];
  const counter = Buffer.alloc(8);
  counter.writeBigUInt64BE(BigInt(Math.floor(Date.now() / 30_000)));
  const digest = createHmac("sha1", Buffer.from(bytes)).update(counter).digest();
  const offset = digest[digest.length - 1] & 15;
  return String((digest.readUInt32BE(offset) & 0x7fffffff) % 1_000_000).padStart(6, "0");
}

async function member(browser: Browser, email: string) {
  const context = await browser.newContext({ baseURL: ORIGIN, viewport: { width: WIDTH, height: 800 } });
  const page = await context.newPage();
  const registered = await mutate(context.request, "/api/v1/auth/register", { full_name: "Synthetic Accessibility Member", email, password });
  expect(registered.status()).toBe(202);
  await page.goto(await testMailLink(email, "verify_email"));
  await page.getByRole("button", { name: "Confirm email" }).click();
  await expect(page.getByRole("status")).toContainText("Email verified");
  await page.goto("/login");
  await page.getByLabel("Email address").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page).toHaveURL(/\/account$/);
  return { context, page };
}

async function staff(browser: Browser, invitation: string) {
  const directory = process.env.DWELLGROUND_TEST_MAILBOX;
  if (!directory) throw new Error("Use scripts/browser_check.py for the guarded test mailbox.");
  const invite = JSON.parse(await readFile(path.join(directory, invitation), "utf8")) as { email: string; bootstrap_token: string };
  const context = await browser.newContext({ baseURL: ORIGIN, viewport: { width: WIDTH, height: 800 } });
  const page = await context.newPage();
  await page.goto("/staff-setup");
  await page.getByLabel("Staff email").fill(invite.email);
  await page.getByLabel("Password", { exact: true }).fill(staffPassword);
  await page.getByLabel("Activation token", { exact: true }).fill(invite.bootstrap_token);
  await page.getByRole("button", { name: "Start authenticator setup" }).click();
  const key = await page.getByLabel("Authenticator setup key").textContent();
  await page.getByLabel("Authenticator code", { exact: true }).fill(authenticatorCode(key!));
  await page.getByRole("button", { name: "Confirm authenticator" }).click();
  await page.getByRole("link", { name: "I have saved my codes — continue" }).click();
  await expect(page.getByRole("heading", { name: "Your account" })).toBeVisible();
  return { context, page };
}

test("every page fits 360px and passes automated WCAG 2.2 AA checks for visitors, members and staff", async ({ browser }) => {
  test.setTimeout(900_000);
  const problems: Problem[] = [];
  const contexts = [];
  try {
    // Control: the checker must catch a deliberately broken page and its width.
    const controlContext = await browser.newContext({ viewport: { width: WIDTH, height: 800 } });
    contexts.push(controlContext);
    const control = await controlContext.newPage();
    await control.setContent('<html lang="en"><body><main><img src="data:image/gif;base64,R0lGODlhAQABAAAAACw="><div style="width:500px">wide</div></main></body></html>');
    const caught = (await new AxeBuilder({ page: control }).withTags(TAGS).analyze()).violations.map((violation) => violation.id);
    expect(caught).toContain("image-alt");
    expect(await control.evaluate(() => document.documentElement.scrollWidth)).toBeGreaterThan(WIDTH);

    const visitor = await browser.newContext({ baseURL: ORIGIN, viewport: { width: WIDTH, height: 800 } });
    contexts.push(visitor);
    const visitorPage = await visitor.newPage();
    watchPolicy(visitorPage, problems);
    for (const route of PUBLIC) await check(visitorPage, route, "visitor", problems);

    // D7 control: pages carry a fresh-nonce script policy, their own scripts carry
    // that nonce, and markup injected later cannot run script.
    const first = await visitor.request.get("/");
    const second = await visitor.request.get("/");
    const nonce = (response: typeof first) => /script-src 'self' 'nonce-([A-Za-z0-9+/=]{24})' 'strict-dynamic'/.exec(response.headers()["content-security-policy"] ?? "")?.[1];
    expect(nonce(first)).toBeTruthy();
    expect(nonce(second)).toBeTruthy();
    expect(nonce(first)).not.toBe(nonce(second));
    expect(await first.text()).toContain(`nonce="${nonce(first)}"`);
    const probe = await visitor.newPage();
    await probe.goto("/", { waitUntil: "load" });
    await probe.evaluate(() => document.body.insertAdjacentHTML("beforeend", '<img alt="" src="data:," onerror="window.injected = 1">'));
    await probe.waitForTimeout(500);
    expect(await probe.evaluate(() => (window as unknown as { injected?: number }).injected)).toBeUndefined();
    await probe.close();

    const tenant = await member(browser, `browser-a11y-tenant-${Date.now()}@example.com`);
    contexts.push(tenant.context);
    for (const route of [...PERSONAL, ...TENANT]) await check(tenant.page, route, "tenant", problems);

    const owner = await member(browser, `browser-a11y-owner-${Date.now()}@example.com`);
    contexts.push(owner.context);
    expect((await mutate(owner.context.request, "/api/v1/auth/landlord-enrollment", { password, acknowledgement: true })).status()).toBe(200);
    const created = await mutate(owner.context.request, "/api/v1/landlord/properties", { request_id: crypto.randomUUID(), label: "Synthetic accessibility unit", private_address: "Hidden accessibility address" });
    expect(created.status()).toBe(200);
    const property = (await created.json()).id as string;
    for (const route of ["/account", ...LANDLORD(property)]) await check(owner.page, route, "landlord", problems);

    for (const [who, invitation] of [["privileged administrator", "a11y-privileged-invite.json"], ["administrator", "a11y-admin-invite.json"], ["property verifier", "a11y-verifier-invite.json"], ["field reporter", "a11y-reporter-invite.json"]]) {
      const account = await staff(browser, invitation);
      contexts.push(account.context);
      for (const route of ["/account", "/account/security", ...STAFF(property)]) await check(account.page, route, who, problems);
      if (who === "administrator") {
        // Only the sole-role administrator moderates; its other tabs are checked too.
        await account.page.goto("/account/moderation", { waitUntil: "load", timeout: 30_000 });
        // Decision 190: short stays are hidden while renting is finished.
        await expect(account.page.getByRole("tab", { name: "Open reports", exact: true })).toBeVisible();
        await expect(account.page.getByRole("tab", { name: "Short-stay question", exact: true })).toHaveCount(0);
        for (const name of MODERATION_TABS) {
          await account.page.getByRole("tab", { name, exact: true }).click();
          await expect(account.page.getByRole("tab", { name, exact: true })).toHaveAttribute("aria-selected", "true");
          await audit(account.page, `${who} /account/moderation tab ${name}`, problems);
        }
      }
    }
  } finally {
    for (const context of contexts) await context.close();
  }
  expect(problems, problems.join("\n")).toEqual([]);
  // Every listed page was actually opened, settled and checked: 16 public,
  // 13 tenant, 11 landlord, 24 for each of the 4 staff roles, and the 4 other
  // moderation tabs for the administrator (140).
  expect(visited.size).toBe(PUBLIC.length + PERSONAL.length + TENANT.length + 1 + LANDLORD("x").length + 4 * (2 + STAFF("x").length) + MODERATION_TABS.length);
});
