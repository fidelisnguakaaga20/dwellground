import { expect, test, type APIRequestContext, type Page } from "@playwright/test";
import { readFile, readdir } from "node:fs/promises";
import path from "node:path";
import { createHmac } from "node:crypto";

test("evidence policy and synthetic document quarantine stay private through lost receipts and withdrawal", async ({ page, context, browser }) => {
  test.setTimeout(90_000);
  await page.setViewportSize({ width: 360, height: 800 });
  const ownerContext = await browser.newContext({ baseURL: "http://127.0.0.1:3000" });
  try {
    const owner = await ownerContext.newPage();
    const email = `browser-evidence-owner-${Date.now()}@example.com`;
    await createViaApi(ownerContext.request, email, "Synthetic Evidence Owner");
    await owner.goto(await testMailLink(email, "verify_email"));
    await owner.getByRole("button", { name: "Confirm email" }).click();
    await expect(owner.getByRole("status")).toContainText("Email verified");
    await signIn(owner, email);
    async function mutate(client: APIRequestContext, url: string, data: unknown) {
      const token = (await (await client.get("/api/v1/auth/csrf")).json()).csrf_token;
      return client.post(url, { data, headers: { Origin: "http://127.0.0.1:3000", "X-CSRF-Token": token } });
    }
    expect((await mutate(ownerContext.request, "/api/v1/auth/landlord-enrollment", { password, acknowledgement: true })).status()).toBe(200);
    const parent = await (await mutate(ownerContext.request, "/api/v1/landlord/properties", { request_id: crypto.randomUUID(), label: "Synthetic evidence unit", private_address: "Hidden evidence address" })).json();
    expect((await ownerContext.request.get("/api/v1/auth/evidence-policy")).status()).toBe(403);
    const directory = process.env.DWELLGROUND_TEST_MAILBOX;
    if (!directory) throw new Error("Use the isolated browser helper.");
    const invite = JSON.parse(await readFile(path.join(directory, "evidence-policy-staff-invite.json"), "utf8")) as { email: string; bootstrap_token: string };
    await page.goto("/staff-setup");
    await page.getByLabel("Staff email").fill(invite.email);
    await page.getByLabel("Password", { exact: true }).fill("Synthetic browser staff passphrase 2026!");
    await page.getByLabel("Activation token", { exact: true }).fill(invite.bootstrap_token);
    await page.getByRole("button", { name: "Start authenticator setup" }).click();
    const key = await page.getByLabel("Authenticator setup key").textContent();
    await page.getByLabel("Authenticator code", { exact: true }).fill(authenticatorCode(key!));
    await page.getByRole("button", { name: "Confirm authenticator" }).click();
    await page.getByRole("link", { name: "I have saved my codes — continue" }).click();
    await accountItem(page, "Account security");
    await page.getByRole("link", { name: "Evidence access and retention policy", exact: true }).click();
    await expect(page.getByTestId("policy-version")).toContainText("Recorded revision: 0");
    await expect(page.getByRole("group", { name: "Identity evidence", exact: true }).getByLabel("Raw retention days from collection")).toHaveValue("");
    await page.route("**/api/v1/auth/evidence-policy", async route => {
      if (route.request().method() === "POST") { await route.fetch(); await route.abort("failed"); } else await route.continue();
    });
    await page.getByRole("button", { name: "Record policy revision", exact: true }).click();
    await expect(page.locator("main").getByRole("alert")).toContainText("Reload policy to check");
    await expect(page.getByRole("button", { name: "Record policy revision", exact: true })).toHaveCount(0);
    await page.unroute("**/api/v1/auth/evidence-policy");
    await page.getByRole("button", { name: "Reload policy", exact: true }).click();
    await expect(page.getByTestId("policy-version")).toContainText("Recorded revision: 1");
    for (const label of ["Processing procedure reference", "Verification procedure reference", "Access procedure reference", "Retention procedure reference", "Incident procedure reference"]) await page.getByLabel(label, { exact: true }).fill(`SYNTH-${label.split(" ")[0].toUpperCase()}-01`);
    for (const category of ["Identity evidence", "Property-specific letting authority", "Visit evidence", "Property photo review"]) {
      const group = page.getByRole("group", { name: category, exact: true });
      await group.getByLabel("Raw retention days from collection", { exact: true }).fill("7");
      await group.getByLabel("Minimal outcome retention days from recording", { exact: true }).fill("30");
      await group.getByLabel("Maximum access duration in seconds", { exact: true }).fill("60");
      await group.getByLabel("Administrator", { exact: true }).check();
      await group.getByLabel("Assigned property verifier", { exact: true }).check();
    }
    const local = (time: number) => new Date(time + 3_600_000).toISOString().slice(0, 16);
    await page.getByLabel("Effective from (Abuja time)", { exact: true }).fill(local(Date.now() - 60_000));
    await page.getByLabel("Review deadline (Abuja time)", { exact: true }).fill(local(Date.now() + 86_400_000));
    await page.getByLabel(/The referenced operator procedures/).check();
    await page.getByLabel("Policy state", { exact: true }).selectOption("recorded");
    await page.getByRole("button", { name: "Record policy revision", exact: true }).click();
    await expect(page.getByTestId("policy-version")).toContainText("Recorded revision: 2 · recorded");
    const detail = await (await context.request.get("/api/v1/auth/evidence-policy")).json();
    expect(detail.intake_enabled).toBe(false); expect(detail.staff_file_access_enabled).toBe(false);
    await owner.bringToFront();
    await owner.goto(`/landlord/properties/${parent.id}/evidence`);
    await expect(owner.locator("main")).toContainText("Policy revision: 2 · recorded");
    await expect(owner.locator("main")).not.toContainText("SYNTH-PROCESSING-01");
    const documents = owner.getByRole("region", { name: "Private document records", exact: true });
    await expect(documents.getByRole("group", { name: "Test harness only — generated fixtures", exact: true })).toBeVisible();
    await documents.getByLabel("Generated fixture file", { exact: true }).setInputFiles(path.join(directory, "synthetic-evidence.pdf"));
    await documents.getByLabel("This file is a generated synthetic fixture.", { exact: true }).check();
    await owner.route("**/evidence/identity/*/upload", async route => { await route.fetch(); await route.abort("failed"); });
    const interruptedUpload = owner.waitForEvent("requestfailed", request => request.method() === "POST" && request.url().includes("/evidence/identity/") && request.url().endsWith("/upload"));
    await documents.getByRole("button", { name: "Retain generated fixture in quarantine", exact: true }).click();
    await interruptedUpload;
    await expect(documents.getByRole("alert")).toContainText("Reload document records to check");
    await expect(documents.locator("input[type=file]")).toHaveCount(0);
    await owner.unroute("**/evidence/identity/*/upload");
    await documents.getByRole("button", { name: "Reload document records", exact: true }).click();
    await expect(documents.getByTestId("evidence-document")).toHaveCount(1);
    await expect(documents.getByTestId("evidence-document")).toContainText("quarantined");
    await expect.poll(async () => {
      const response = await ownerContext.request.get(`/api/v1/landlord/properties/${parent.id}/evidence`);
      return (await response.json()).items[0].scan_state;
    }, { timeout: 30_000 }).toBe("scanned");
    await documents.getByRole("button", { name: "Reload document records", exact: true }).click();
    await expect(documents.getByTestId("evidence-document")).toContainText("Antivirus scan recorded. Safe viewing is still unavailable.");
    const privateRecords = await (await ownerContext.request.get(`/api/v1/landlord/properties/${parent.id}/evidence`)).json();
    expect(privateRecords.items).toHaveLength(1);
    expect(privateRecords.intake_enabled).toBe(false); expect(privateRecords.staff_file_access_enabled).toBe(false);
    expect(privateRecords.items[0].scan_state).toBe("scanned");
    await expect.poll(async () => {
      const response = await ownerContext.request.get(`/api/v1/landlord/properties/${parent.id}/evidence`);
      return (await response.json()).items[0].derivative_state;
    }, { timeout: 30_000 }).toBe("ready");
    await documents.getByRole("button", { name: "Reload document records", exact: true }).click();
    await expect(documents.getByTestId("evidence-document")).toContainText("1 private page(s) prepared. Viewing remains disabled.");
    const preparedRecords = await (await ownerContext.request.get(`/api/v1/landlord/properties/${parent.id}/evidence`)).json();
    expect(preparedRecords.items[0].derivative_pages).toBe(1);
    expect(preparedRecords.items[0].preview_available).toBe(false);
    await expect(documents.getByRole("link", { name: /open|download|preview/i })).toHaveCount(0);

    expect(JSON.stringify(privateRecords)).not.toContain("synthetic-evidence.pdf");
    expect((await context.request.get(`/api/v1/landlord/properties/${parent.id}/evidence`)).status()).toBe(403);
    expect((await ownerContext.request.get(`/api/v1/landlord/properties/${parent.id}/evidence/${privateRecords.items[0].id}/preview`)).status()).toBe(404);
    await owner.route("**/evidence/*/remove", async route => { await route.fetch(); await route.abort("failed"); });
    await documents.getByRole("button", { name: "Remove document 1 from selection", exact: true }).click();
    await expect(documents.getByRole("alert")).toContainText("Reload document records before");
    await owner.unroute("**/evidence/*/remove");
    await documents.getByRole("button", { name: "Reload document records", exact: true }).click();
    await expect(documents.getByTestId("evidence-document")).toContainText("removed");
    await expect(documents.getByTestId("evidence-document")).toContainText("Scanning cancelled");
    await expect(documents.getByTestId("evidence-document")).toContainText("Page preparation cancelled");
    await expect(documents.getByRole("button", { name: "Remove document 1 from selection", exact: true })).toHaveCount(0);
    expect(await owner.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    expect(await owner.evaluate(() => localStorage.length + sessionStorage.length)).toBe(0);
    const ownerShell = await ownerContext.request.get(`/landlord/properties/${parent.id}/evidence`);
    expect(ownerShell.headers()["cache-control"]).toContain("no-store");
    expect(ownerShell.headers()["referrer-policy"]).toBe("no-referrer");
    expect(ownerShell.headers()["x-content-type-options"]).toBe("nosniff");
    // Decision 171: no page may be framed by another site.
    expect(ownerShell.headers()["x-frame-options"]).toBe("DENY");
    expect(ownerShell.headers()["content-security-policy"]).toContain("frame-ancestors 'none'");
    const home = await ownerContext.request.get("/");
    expect(home.headers()["x-frame-options"]).toBe("DENY");
    expect(home.headers()["referrer-policy"]).toBe("strict-origin-when-cross-origin");
    expect(home.headers()["permissions-policy"]).toContain("camera=()");
    await page.getByLabel("Policy state", { exact: true }).selectOption("withdrawn");
    await page.getByLabel("Withdrawal reason", { exact: true }).selectOption("access_concern");
    await page.getByRole("button", { name: "Record policy revision", exact: true }).click();
    await expect(page.getByTestId("policy-version")).toContainText("Recorded revision: 3 · withdrawn");
    await documents.getByRole("button", { name: "Reload document records", exact: true }).click();
    await expect(documents.locator("input[type=file]")).toHaveCount(0);
    await expect(documents).toContainText("Document intake is disabled");
    await expect(page.getByRole("region", { name: "Policy history", exact: true })).toContainText("Revision 2: recorded");
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    expect(await page.evaluate(() => localStorage.length + sessionStorage.length)).toBe(0);
    const shell = await context.request.get("/account/evidence-policy");
    expect(shell.headers()["cache-control"]).toContain("no-store");
    expect(shell.headers()["referrer-policy"]).toBe("no-referrer");
    expect(shell.headers()["x-content-type-options"]).toBe("nosniff");
    expect(await shell.text()).not.toContain("SYNTH-PROCESSING-01");
    expect((await mutate(context.request, "/api/v1/auth/logout", {})).status()).toBe(200);
    await page.evaluate(() => window.dispatchEvent(new Event("focus")));
    await expect(page).toHaveURL(/\/login$/);
  } finally { await ownerContext.close(); }
});

test("pilot decisions require privileged MFA, recover lost receipts and never publish owner drafts", async ({ page, context, browser }) => {
  test.setTimeout(150_000);
  await page.setViewportSize({ width: 360, height: 800 });
  const ownerContext = await browser.newContext({ baseURL: "http://127.0.0.1:3000" });
  try {
    const owner = await ownerContext.newPage();
    const email = `browser-pilot-owner-${Date.now()}@example.com`;
    await createViaApi(ownerContext.request, email, "Synthetic Pilot Owner");
    await owner.goto(await testMailLink(email, "verify_email"));
    await owner.getByRole("button", { name: "Confirm email" }).click();
    await expect(owner.getByRole("status")).toContainText("Email verified");
    await signIn(owner, email);
    async function mutate(client: APIRequestContext, url: string, data: unknown) {
      const token = (await (await client.get("/api/v1/auth/csrf")).json()).csrf_token;
      return client.post(url, { data, headers: { Origin: "http://127.0.0.1:3000", "X-CSRF-Token": token } });
    }
    expect((await mutate(ownerContext.request, "/api/v1/auth/landlord-enrollment", { password, acknowledgement: true })).status()).toBe(200);
    const parent = await (await mutate(ownerContext.request, "/api/v1/landlord/properties", { request_id: crypto.randomUUID(), label: "Synthetic pilot unit", property_type: "flat", private_address: "Hidden pilot address" })).json();
    expect((await ownerContext.request.get("/api/v1/auth/pilot")).status()).toBe(403);
    expect((await ownerContext.request.get(`/api/v1/landlord/properties/${parent.id}/coverage`)).status()).toBe(200);
    const directory = process.env.DWELLGROUND_TEST_MAILBOX;
    if (!directory) throw new Error("Use the isolated browser helper.");
    const invite = JSON.parse(await readFile(path.join(directory, "pilot-staff-invite.json"), "utf8")) as { email: string; bootstrap_token: string };
    await page.goto("/staff-setup");
    await page.getByLabel("Staff email").fill(invite.email);
    await page.getByLabel("Password", { exact: true }).fill("Synthetic browser staff passphrase 2026!");
    await page.getByLabel("Activation token", { exact: true }).fill(invite.bootstrap_token);
    await page.getByRole("button", { name: "Start authenticator setup" }).click();
    const key = await page.getByLabel("Authenticator setup key").textContent();
    await page.getByLabel("Authenticator code", { exact: true }).fill(authenticatorCode(key!));
    await page.getByRole("button", { name: "Confirm authenticator" }).click();
    await page.getByRole("link", { name: "I have saved my codes — continue" }).click();
    await accountItem(page, "Account security");
    await page.getByRole("link", { name: "Pilot operating decisions", exact: true }).click();
    await expect(page.getByText("Recorded revision: 0", { exact: false })).toBeVisible();
    await page.route("**/api/v1/auth/pilot", async route => {
      if (route.request().method() === "POST") { await route.fetch(); await route.abort("failed"); }
      else await route.continue();
    });
    await page.getByRole("button", { name: "Record decision revision", exact: true }).click();
    await expect(page.locator("main").getByRole("alert")).toContainText("Reload decisions to check");
    await page.unroute("**/api/v1/auth/pilot");
    await page.getByRole("button", { name: "Reload decisions", exact: true }).click();
    await expect(page.getByText("Recorded revision: 1", { exact: false })).toBeVisible();
    async function place(label: string, kind: string, parentId: string | null) {
      const result = await mutate(context.request, "/api/v1/auth/geography", { request_id: crypto.randomUUID(), label, kind, parent_id: parentId });
      expect(result.status()).toBe(200); return (await result.json()).id as string;
    }
    const country = await place("Synthetic Pilot Country", "country", null);
    const region = await place("Synthetic Pilot FCT", "region", country);
    const first = await place("Synthetic Pilot First Area", "neighborhood", region);
    await place("Synthetic Pilot Second Area", "neighborhood", region);
    expect((await mutate(ownerContext.request, `/api/v1/landlord/properties/${parent.id}/location`, { node_id: first, expected_version: 0, expected_property_version: 1 })).status()).toBe(200);
    await page.getByRole("button", { name: "Reload decisions", exact: true }).click();
    await page.getByRole("button", { name: "Synthetic Pilot Country", exact: true }).click();
    await page.getByRole("button", { name: "Synthetic Pilot FCT", exact: true }).click();
    await page.getByRole("button", { name: "Synthetic Pilot First Area", exact: true }).click();
    await page.getByRole("button", { name: "Include this neighborhood", exact: true }).click();
    await page.getByRole("button", { name: "Synthetic Pilot FCT", exact: true }).click();
    await page.getByRole("button", { name: "Synthetic Pilot Second Area", exact: true }).click();
    await page.getByRole("button", { name: "Include this neighborhood", exact: true }).click();
    await page.getByLabel("Decision state", { exact: true }).selectOption("approved");
    await page.getByLabel("Flats", { exact: true }).check();
    await page.getByLabel("Water arrangements", { exact: true }).check();
    for (const label of ["Coverage and boundary decision reference", "Verification procedure reference", "Reviewer responsibility reference", "Privacy and retention reference"]) await page.getByLabel(label, { exact: true }).fill("SYNTH-APPROVED-PROCEDURE-01");
    const local = (date: Date) => new Date(date.getTime() + 3600000).toISOString().slice(0, 16);
    await page.getByLabel("Effective from (Abuja time)", { exact: true }).fill(local(new Date(Date.now() - 3600000)));
    await page.getByLabel("Decision valid until (Abuja time)", { exact: true }).fill(local(new Date(Date.now() + 86400000)));
    await page.getByLabel("The referenced boundary decision confirms these areas are within FCT", { exact: true }).check();
    await page.getByLabel("The operator has already approved the referenced verification, responsibility and privacy procedures", { exact: true }).check();
    await page.getByRole("button", { name: "Record decision revision", exact: true }).click();
    await expect(page.getByRole("status")).toContainText("Decision revision recorded");
    await expect(page.getByText("Recorded revision: 2", { exact: false })).toBeVisible();
    const view = await (await ownerContext.request.get(`/api/v1/landlord/properties/${parent.id}/coverage`)).json();
    expect(view.supported).toBe(true); expect(view.publication_eligible).toBe(false);
    expect(JSON.stringify(view)).not.toContain("SYNTH-APPROVED");
    await page.getByLabel("Decision state", { exact: true }).selectOption("withdrawn");
    await page.getByLabel("Withdrawal reason", { exact: true }).selectOption("policy_change");
    await page.getByRole("button", { name: "Record decision revision", exact: true }).click();
    await expect(page.getByText("Recorded revision: 3", { exact: false })).toBeVisible();
    expect((await (await ownerContext.request.get(`/api/v1/landlord/properties/${parent.id}/coverage`)).json()).supported).toBe(false);
    const html = await context.request.get("/account/pilot");
    expect(html.headers()["cache-control"]).toContain("no-store");
    expect(html.headers()["referrer-policy"]).toBe("no-referrer");
    expect(html.headers()["x-content-type-options"]).toBe("nosniff");
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    expect(await page.evaluate(() => localStorage.length + sessionStorage.length)).toBe(0);
    await expect(page.locator("main")).not.toContainText("Hidden pilot address");
    // F28: the privileged administrator invites a staff member, who chooses their own password.
    await page.goto("/account/staff");
    await expect(page.getByRole("heading", { name: "Staff accounts", exact: true })).toBeVisible();
    const staffEmail = `browser-staff-${Date.now()}@example.com`;
    await page.getByLabel("Full name", { exact: true }).fill("Synthetic Browser Reporter");
    await page.getByLabel("Work email", { exact: true }).fill(staffEmail);
    await page.getByRole("combobox", { name: "Role", exact: true }).selectOption("field_reporter");
    await page.getByRole("button", { name: "Send invitation", exact: true }).click();
    await expect(page.getByRole("status")).toContainText(`Invitation emailed to ${staffEmail}`);
    const staffCard = page.getByRole("article", { name: "Synthetic Browser Reporter" });
    await expect(staffCard).toContainText("Invitation sent");
    const inviteeContext = await browser.newContext({ baseURL: "http://127.0.0.1:3000" });
    try {
      const invitee = await inviteeContext.newPage();
      await invitee.goto(await testMailLink(staffEmail, "staff_invite"));
      await expect(invitee.getByText("Your invitation link is filled in.", { exact: false })).toBeVisible();
      expect(invitee.url()).not.toContain("token");
      await invitee.getByLabel("Staff email").fill(staffEmail);
      await invitee.getByLabel("Password", { exact: true }).fill("Synthetic invited staff passphrase 2026!");
      await invitee.getByRole("button", { name: "Start authenticator setup" }).click();
      const inviteeKey = await invitee.getByLabel("Authenticator setup key").textContent();
      await invitee.getByLabel("Authenticator code", { exact: true }).fill(authenticatorCode(inviteeKey!));
      await invitee.getByRole("button", { name: "Confirm authenticator" }).click();
      await expect(invitee.getByRole("list", { name: "Backup codes" })).toBeVisible();
    } finally { await inviteeContext.close(); }
    await page.reload();
    await expect(staffCard).toContainText("Set up");
    page.once("dialog", dialog => dialog.accept());
    await staffCard.getByRole("button", { name: "Suspend", exact: true }).click();
    await expect(page.getByRole("status")).toContainText("suspended and signed out everywhere");
    await staffCard.getByRole("button", { name: "Show history", exact: true }).click();
    await expect(staffCard).toContainText("New staff member");
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    expect((await mutate(context.request, "/api/v1/auth/logout", {})).status()).toBe(200);
    await page.evaluate(() => window.dispatchEvent(new Event("focus")));
    await expect(page).toHaveURL(/\/login$/);
  } finally { await ownerContext.close(); }
});

test("preliminary assignments require independent MFA staff, recover lost acceptance and cancel on owner withdrawal", async ({ page, context, browser, request }) => {
  // Includes native evidence preparation, consent, private viewing and findings; keep retries at zero.
  test.setTimeout(120_000);
  await page.setViewportSize({ width: 360, height: 800 });
  const staffContext = await browser.newContext({ baseURL: "http://127.0.0.1:3000", viewport: { width: 360, height: 800 } });
  const ownerContext = await browser.newContext({ baseURL: "http://127.0.0.1:3000", viewport: { width: 360, height: 800 } });
  try {
    const verifierPage = await staffContext.newPage();
    const owner = await ownerContext.newPage();
    const directory = process.env.DWELLGROUND_TEST_MAILBOX;
    if (!directory) throw new Error("Use the isolated browser helper.");
    async function activate(target: Page, filename: string) {
      const invite = JSON.parse(await readFile(path.join(directory!, filename), "utf8")) as { email: string; bootstrap_token: string };
      await target.goto("/staff-setup");
      await target.getByLabel("Staff email").fill(invite.email);
      await target.getByLabel("Password", { exact: true }).fill("Synthetic browser staff passphrase 2026!");
      await target.getByLabel("Activation token", { exact: true }).fill(invite.bootstrap_token);
      await target.getByRole("button", { name: "Start authenticator setup" }).click();
      const key = await target.getByLabel("Authenticator setup key").textContent();
      await target.getByLabel("Authenticator code", { exact: true }).fill(authenticatorCode(key!));
      await target.getByRole("button", { name: "Confirm authenticator" }).click();
      await target.getByRole("link", { name: "I have saved my codes — continue" }).click();
      await accountItem(target, "Account security");
      await target.getByRole("link", { name: "Preliminary verification assignments", exact: true }).click();
    }
    async function mutate(client: APIRequestContext, url: string, data: unknown) {
      const token = (await (await client.get("/api/v1/auth/csrf")).json()).csrf_token;
      return client.post(url, { data, headers: { Origin: "http://127.0.0.1:3000", "X-CSRF-Token": token } });
    }
    await activate(verifierPage, "assignment-verifier-invite.json");
    const verifierId = (await (await staffContext.request.get("/api/v1/auth/me")).json()).id as string;
    await activate(page, "assignment-admin-invite.json");
    const email = `browser-assignment-owner-${Date.now()}@example.com`;
    await createViaApi(ownerContext.request, email, "Synthetic Assignment Owner");
    await owner.goto(await testMailLink(email, "verify_email"));
    await owner.getByRole("button", { name: "Confirm email" }).click();
    await expect(owner.getByRole("status")).toContainText("Email verified");
    await signIn(owner, email);
    expect((await mutate(ownerContext.request, "/api/v1/auth/landlord-enrollment", { password, acknowledgement: true })).status()).toBe(200);
    const parent = await (await mutate(ownerContext.request, "/api/v1/landlord/properties", { request_id: crypto.randomUUID(), label: "Hidden assignment label", property_type: "flat", bedrooms: 0, bathrooms: 1, furnishing: "unfurnished", area_description: "Hidden assignment area", description: "Hidden assignment text", private_address: "Fictional assignment private address" })).json();
    const propertyApi = `/api/v1/landlord/properties/${parent.id}`;
    const terms = { expected_version: 0, rent_amount_kobo: 200_000_001, rent_period: "year", upfront_periods: 1, available_from: "2026-10-01", no_other_mandatory_charges: true, charges: ["caution_deposit", "service", "agreement", "estate", "utility_deposit"].map((category) => ({ category, purpose: `${category.replaceAll("_", " ")} charge`, amount_kobo: 0, currency: "NGN", mandatory: true, refundability: "non_refundable", frequency: "once", due_before_move_in_kobo: 0, receiving_party: "Hidden assignment recipient" })) };
    expect((await mutate(ownerContext.request, `${propertyApi}/rental-offer`, terms)).status()).toBe(200);
    expect((await mutate(ownerContext.request, `${propertyApi}/availability`, { state: "available", expected_version: 0, expected_property_version: 1, expected_offer_version: 1 })).status()).toBe(200);
    const policyContext = await browser.newContext({ baseURL: "http://127.0.0.1:3000" });
    try {
      const policyPage = await policyContext.newPage();
      await activate(policyPage, "access-policy-staff-invite.json");
      const policyVersion = (await (await policyContext.request.get("/api/v1/auth/evidence-policy")).json()).version;
      expect((await mutate(policyContext.request, "/api/v1/auth/evidence-policy", {
        expected_version: policyVersion, state: "recorded", processing_reference: "SYNTH-PROCESSING", verification_reference: "SYNTH-VERIFICATION", access_reference: "SYNTH-ACCESS", retention_reference: "SYNTH-RETENTION", incident_reference: "SYNTH-INCIDENT", underlying_approval_confirmed: true,
        valid_from: new Date(Date.now() - 60000).toISOString(), valid_until: new Date(Date.now() + 86400000).toISOString(),
        rules: ["identity", "letting_authority", "visit_evidence", "photo_review"].map(category => ({ category, raw_retention_days: 7, outcome_retention_days: 30, reviewer_roles: ["administrator", "property_verifier"], access_seconds: 60 }))
      })).status()).toBe(200);
      expect((await policyContext.request.get(`/api/v1/auth/evidence-access/${parent.id}/photo_review`)).status()).toBe(403);
    } finally { await policyContext.close(); }
    async function uploadFixture(url: string, filename: string) {
      const token = (await (await ownerContext.request.get("/api/v1/auth/csrf")).json()).csrf_token;
      return ownerContext.request.post(url, { data: await readFile(path.join(directory!, filename)), headers: { Origin: "http://127.0.0.1:3000", "X-CSRF-Token": token, "Content-Type": "application/octet-stream" } });
    }
    expect((await uploadFixture(`${propertyApi}/photos/${crypto.randomUUID()}/upload`, "synthetic-review-photo.png")).status()).toBe(200);
    await expect.poll(async () => (await (await ownerContext.request.get(`${propertyApi}/photos`)).json()).items[0].processing.status, { timeout: 30000 }).toBe("ready");
    expect((await uploadFixture(`${propertyApi}/evidence/identity/${crypto.randomUUID()}/upload`, "synthetic-evidence.pdf")).status()).toBe(200);
    await expect.poll(async () => (await (await ownerContext.request.get(`${propertyApi}/evidence`)).json()).items[0].derivative_state, { timeout: 30000 }).toBe("ready");
    const review = await (await ownerContext.request.get(`${propertyApi}/review`)).json();
    expect((await mutate(ownerContext.request, `${propertyApi}/review/submit`, { expected_version: review.version, expected_context: review.context_digest })).status()).toBe(200);
    await page.getByRole("button", { name: "Reload assignments", exact: true }).click();
    await page.getByTestId(`assignment-candidate-${parent.id}`).getByRole("button", { name: "Open submitted candidate", exact: true }).click();
    await expect(page.getByTestId("assignment-status")).toHaveText("Unassigned");
    const dueDate = new Date(Date.now() + 3_600_000);
    const localDue = new Date(dueDate.getTime() - dueDate.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
    async function assignWork() {
      await page.getByLabel("Eligible verifier", { exact: true }).selectOption(verifierId);
      await page.getByLabel("Due date and time (your local time)", { exact: true }).fill(localDue);
      await page.getByRole("button", { name: "Assign preliminary work", exact: true }).click();
      await expect(page.getByTestId("assignment-status")).toHaveText("Awaiting verifier response");
    }
    await assignWork();
    const api = `/api/v1/auth/verification-assignments/${parent.id}`;
    const result = await context.request.get(api);
    expect(result.headers()["cache-control"]).toContain("no-store");
    expect((await result.json()).findings_state).toBe("separate_checklist");
    for (const hidden of [email, "Hidden assignment label", "Hidden assignment area", "Hidden assignment text", "Fictional assignment private address", "Hidden assignment recipient"]) {
      await expect(page.locator("main")).not.toContainText(hidden);
      expect(await result.text()).not.toContain(hidden);
    }
    expect((await request.get(api)).status()).toBe(401);
    expect((await ownerContext.request.get(api)).status()).toBe(403);
    expect((await staffContext.request.get("/api/v1/auth/verification-assignments/verifiers")).status()).toBe(403);
    expect((await staffContext.request.get(`${propertyApi}/photos`)).status()).toBe(403);
    await verifierPage.getByRole("button", { name: "Reload assignments", exact: true }).click();
    await verifierPage.getByTestId(`assignment-${parent.id}`).getByRole("button", { name: "Open assignment", exact: true }).click();
    await verifierPage.route("**/respond", async (route) => { await route.fetch(); await route.abort("failed"); });
    await verifierPage.getByRole("button", { name: "Accept preliminary work", exact: true }).click();
    await expect(verifierPage.locator("main").getByRole("alert")).toContainText("Reload current assignment");
    await verifierPage.unroute("**/respond");
    await verifierPage.getByRole("button", { name: "Reload current assignment", exact: true }).click();
    await expect(verifierPage.getByTestId("assignment-status")).toHaveText("Accepted — checks not completed");
    const visitPage = await staffContext.newPage();
    try {
      await visitPage.bringToFront();
      await visitPage.goto(`/account/field-visits/${parent.id}`);
      await expect(visitPage.getByTestId("visit-status")).toHaveText("No visit proposed");
      const visitWindow = await visitPage.evaluate(() => [10, 25].map(minutes => {
        const value = new Date(Date.now() + minutes * 60_000);
        return new Date(value.getTime() - value.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
      }));
      await visitPage.getByLabel("Starts (your local time)", { exact: true }).fill(visitWindow[0]);
      await visitPage.getByLabel("Ends (your local time)", { exact: true }).fill(visitWindow[1]);
      await visitPage.getByRole("button", { name: "Propose visit time", exact: true }).click();
      await expect(visitPage.getByTestId("visit-status")).toHaveText("Awaiting owner consent");
      await owner.bringToFront();
      await owner.goto(`/landlord/properties/${parent.id}/field-visit`);
      await expect(owner.getByTestId("visit-status")).toHaveText("Awaiting owner consent");
      await expect(owner.getByRole("button", { name: "Agree to proposed time", exact: true })).toBeDisabled();
      await owner.getByLabel("I agree to this proposed time only", { exact: true }).check();
      await owner.route("**/api/v1/landlord/properties/*/field-visit", async route => {
        if (route.request().method() !== "POST") return route.continue();
        await route.fetch(); await route.abort("failed");
      });
      const lostConsent = owner.waitForEvent("requestfailed", request => request.method() === "POST" && request.url().endsWith("/field-visit"));
      await owner.getByRole("button", { name: "Agree to proposed time", exact: true }).click();
      await lostConsent;
      await expect(owner.locator("main").getByRole("alert")).toContainText("Reload visit details");
      await expect(owner.getByTestId("visit-status")).toHaveCount(0);
      await owner.unroute("**/api/v1/landlord/properties/*/field-visit");
      await owner.getByRole("button", { name: "Reload visit details", exact: true }).click();
      await expect(owner.getByTestId("visit-status")).toHaveText("Owner agreed to this time");
      await owner.getByRole("button", { name: "Cancel visit arrangement", exact: true }).click();
      await expect(owner.getByTestId("visit-status")).toHaveText("Visit arrangement cancelled");
      const ownerShell = await ownerContext.request.get(`/landlord/properties/${parent.id}/field-visit`);
      const staffShell = await staffContext.request.get(`/account/field-visits/${parent.id}`);
      for (const shell of [ownerShell, staffShell]) {
        expect(shell.headers()["cache-control"]).toContain("no-store");
        expect(shell.headers()["referrer-policy"]).toBe("no-referrer");
        expect(shell.headers()["x-content-type-options"]).toBe("nosniff");
      }
      const visitResult = await (await ownerContext.request.get(`${propertyApi}/field-visit`)).json();
      expect(visitResult.visit_completed).toBe(false); expect(visitResult.publication_eligible).toBe(false);
      expect(JSON.stringify(visitResult)).not.toContain(verifierId);
      expect((await context.request.get(`/api/v1/auth/field-visits/${parent.id}`)).status()).toBe(403);
      await expect(owner.locator("main")).not.toContainText("Fictional assignment private address");
      expect(await owner.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
      expect(await owner.evaluate(() => localStorage.length + sessionStorage.length)).toBe(0);
      await owner.evaluate(() => window.dispatchEvent(new Event("pagehide")));
      await expect(owner.getByTestId("visit-status")).toHaveCount(0);
    } finally { await visitPage.close(); }
    expect((await (await ownerContext.request.get(`${propertyApi}/review`)).json()).publication_eligible).toBe(false);
    const reviewPage = await staffContext.newPage();
    try {
      await reviewPage.bringToFront();
      await reviewPage.goto(`/account/evidence-review/${parent.id}`);
      const shell = await staffContext.request.get(`/account/evidence-review/${parent.id}`);
      expect(shell.headers()["cache-control"]).toContain("no-store");
      expect(shell.headers()["referrer-policy"]).toBe("no-referrer");
      const imageResponse = reviewPage.waitForResponse(response => response.url().includes("/evidence-access/grants/") && response.url().endsWith("/read"));
      await reviewPage.getByRole("button", { name: "View image 1 (page 1)", exact: true }).click();
      const imageBytes = await imageResponse;
      expect(imageBytes.status()).toBe(200); expect(imageBytes.headers()["cache-control"]).toContain("no-store");
      await expect(reviewPage.getByAltText("Private review image", { exact: true })).toBeVisible();
      const blobUrl = await reviewPage.getByAltText("Private review image", { exact: true }).getAttribute("src");
      expect(blobUrl?.startsWith("blob:")).toBe(true);
      await reviewPage.getByRole("button", { name: "Close image and revoke access", exact: true }).click();
      await expect(reviewPage.getByAltText("Private review image", { exact: true })).toHaveCount(0);
      await expect(reviewPage.getByRole("status")).toContainText("temporary server access revoked");
      expect(await reviewPage.evaluate(async url => { try { await fetch(url!); return false; } catch { return true; } }, blobUrl)).toBe(true);
      await reviewPage.getByLabel("Review category", { exact: true }).selectOption("identity");
      await reviewPage.route("**/api/v1/auth/evidence-access/grants/*/read", async route => { await route.fetch(); await route.abort("failed"); });
      await reviewPage.getByRole("button", { name: "View image 1 (page 1)", exact: true }).click();
      await expect(reviewPage.locator("main").getByRole("alert")).toContainText("request may have been recorded");
      await expect(reviewPage.getByAltText("Private review image", { exact: true })).toHaveCount(0);
      await reviewPage.unroute("**/api/v1/auth/evidence-access/grants/*/read");
      await reviewPage.getByRole("button", { name: "Reload review access", exact: true }).click();
      await reviewPage.getByRole("button", { name: "View image 1 (page 1)", exact: true }).click();
      await expect(reviewPage.getByAltText("Private review image", { exact: true })).toBeVisible();
      await reviewPage.route("**/api/v1/auth/evidence-access/grants/*/revoke", async route => { await route.fetch(); await route.abort("failed"); });
      await reviewPage.getByRole("button", { name: "Close image and revoke access", exact: true }).click();
      await expect(reviewPage.locator("main").getByRole("alert")).toContainText("Revocation could not be confirmed");
      await expect(reviewPage.getByAltText("Private review image", { exact: true })).toHaveCount(0);
      await reviewPage.unroute("**/api/v1/auth/evidence-access/grants/*/revoke");
      await reviewPage.getByRole("button", { name: "Reload review access", exact: true }).click();
      await reviewPage.getByRole("button", { name: "View image 1 (page 1)", exact: true }).click();
      await expect(reviewPage.getByAltText("Private review image", { exact: true })).toBeVisible();
      await reviewPage.evaluate(() => window.dispatchEvent(new Event("pagehide")));
      await expect(reviewPage.getByAltText("Private review image", { exact: true })).toHaveCount(0);
      expect(await reviewPage.evaluate(() => localStorage.length + sessionStorage.length)).toBe(0);
      expect(await reviewPage.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    } finally { await reviewPage.close(); }
    const findingsPage = await staffContext.newPage();
    try {
      await findingsPage.setViewportSize({ width: 360, height: 800 });
      await findingsPage.bringToFront();
      const shell = await findingsPage.goto(`/account/verification-findings/${parent.id}`);
      expect(shell?.headers()["cache-control"]).toContain("no-store");
      expect(shell?.headers()["referrer-policy"]).toBe("no-referrer");
      await expect(findingsPage.getByTestId("finding-status")).toContainText("not started");
      await findingsPage.getByLabel("Observation", { exact: true }).selectOption("supports_review");
      await findingsPage.getByLabel("Supporting prepared image", { exact: true }).selectOption({ index: 1 });
      const save = findingsPage.getByRole("button", { name: "Save preliminary finding", exact: true });
      await expect(save).toBeDisabled();
      await findingsPage.getByRole("checkbox", { name: "I reviewed this current prepared image" }).check();
      await findingsPage.route("**/api/v1/auth/verification-findings/*/identity/save", async route => { await route.fetch(); await route.abort("failed"); });
      const failed = findingsPage.waitForEvent("requestfailed", request => request.url().endsWith("/identity/save"));
      await save.click();
      await failed;
      await expect(findingsPage.locator("main").getByRole("alert")).toContainText("check whether the action was recorded");
      await expect(findingsPage.getByTestId("finding-status")).toHaveCount(0);
      await findingsPage.unroute("**/api/v1/auth/verification-findings/*/identity/save");
      await findingsPage.getByRole("button", { name: "Reload findings", exact: true }).click();
      await expect(findingsPage.getByTestId("finding-status")).toContainText("draft");
      await findingsPage.getByRole("button", { name: "Submit finding for later review", exact: true }).click();
      await expect(findingsPage.getByTestId("finding-status")).toContainText("submitted");
      await expect(findingsPage.getByTestId("finding-status")).toContainText("Unreviewed");
      await expect(findingsPage.getByRole("button", { name: "Save preliminary finding", exact: true })).toHaveCount(0);
      await findingsPage.getByLabel("Independent check", { exact: true }).selectOption("property_visit");
      await expect(findingsPage.getByLabel("Observation", { exact: true }).locator("option")).toHaveCount(3);
      await findingsPage.getByLabel("Observation", { exact: true }).selectOption("supports_review");
      await expect(findingsPage.getByText("No current visit photograph is available", { exact: false })).toBeVisible();
      await expect(findingsPage.getByRole("button", { name: "Save preliminary finding", exact: true })).toBeDisabled();
      await findingsPage.getByLabel("Observation", { exact: true }).selectOption("not_established");
      await findingsPage.getByLabel("Reason", { exact: true }).selectOption("visit_pending");
      await findingsPage.getByRole("button", { name: "Save preliminary finding", exact: true }).click();
      await expect(findingsPage.getByTestId("finding-status")).toContainText("draft");
      expect(await findingsPage.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
      expect(await findingsPage.evaluate(() => localStorage.length + sessionStorage.length)).toBe(0);
      await findingsPage.evaluate(() => window.dispatchEvent(new Event("pagehide")));
      await expect(findingsPage.getByTestId("finding-status")).toHaveCount(0);
    } finally { await findingsPage.close(); }
    await page.getByRole("button", { name: "Reload current assignment", exact: true }).click();
    await page.getByRole("button", { name: "Cancel assignment", exact: true }).click();
    await expect(page.getByTestId("assignment-status")).toHaveText("Cancelled");
    await assignWork();
    await verifierPage.getByRole("button", { name: "Reload current assignment", exact: true }).click();
    await verifierPage.getByLabel("Reason to decline", { exact: true }).selectOption("capacity");
    await verifierPage.getByRole("button", { name: "Decline preliminary work", exact: true }).click();
    await expect(verifierPage.getByTestId("assignment-status")).toHaveText("Declined");
    await page.getByRole("button", { name: "Reload current assignment", exact: true }).click();
    await assignWork();
    await owner.goto(`/landlord/properties/${parent.id}/review`);
    await owner.getByRole("button", { name: "Withdraw review request", exact: true }).click();
    await expect(owner.getByTestId("review-status")).toHaveText("Draft");
    await expect(owner.getByRole("region", { name: "Current review request", exact: true })).toContainText("You withdrew the last request");
    await verifierPage.getByRole("button", { name: "Reload current assignment", exact: true }).click();
    await expect(verifierPage.locator("main").getByRole("alert")).toContainText("not found");
    expect((await staffContext.request.get(api)).status()).toBe(404);
    const shell = await context.request.get("/account/verification-assignments");
    expect(shell.headers()["cache-control"]).toContain("no-store");
    expect(await shell.text()).not.toContain(email);
    for (const target of [page, verifierPage]) {
      expect(await target.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
      expect(await target.evaluate(() => localStorage.length + sessionStorage.length)).toBe(0);
    }
    expect((await mutate(staffContext.request, "/api/v1/auth/logout", {})).status()).toBe(200);
    await verifierPage.evaluate(() => window.dispatchEvent(new Event("focus")));
    await expect(verifierPage).toHaveURL(/\/login$/);
  } finally { await staffContext.close(); await ownerContext.close(); }
});

test("provisional geography uses privileged MFA, keeps owner selection private and recovers uncertain saves", async ({ page, context, browser, request }) => {
  test.setTimeout(90_000);
  await page.setViewportSize({ width: 360, height: 800 });
  const directory = process.env.DWELLGROUND_TEST_MAILBOX;
  if (!directory) throw new Error("Use the isolated browser helper.");
  const invite = JSON.parse(await readFile(path.join(directory, "geography-staff-invite.json"), "utf8")) as { email: string; bootstrap_token: string };
  await page.goto("/staff-setup");
  await page.getByLabel("Staff email").fill(invite.email);
  await page.getByLabel("Password", { exact: true }).fill("Synthetic browser staff passphrase 2026!");
  await page.getByLabel("Activation token", { exact: true }).fill(invite.bootstrap_token);
  await page.getByRole("button", { name: "Start authenticator setup" }).click();
  const key = await page.getByLabel("Authenticator setup key").textContent();
  await page.getByLabel("Authenticator code", { exact: true }).fill(authenticatorCode(key!));
  await page.getByRole("button", { name: "Confirm authenticator" }).click();
  await page.getByRole("link", { name: "I have saved my codes — continue" }).click();
  await accountItem(page, "Account security");
  await page.getByRole("link", { name: "Provisional location catalog", exact: true }).click();
  for (const [kind, label] of [["country", "Browser Synthetic Country"], ["region", "Browser Synthetic FCT"], ["neighborhood", "Browser Synthetic Neighborhood"], ["locality", "Browser Synthetic Estate"]]) {
    await page.getByLabel("Place type", { exact: true }).selectOption(kind);
    await page.getByLabel("Place label", { exact: true }).fill(label);
    await page.getByRole("button", { name: "Add provisional place", exact: true }).click();
    await page.getByRole("button", { name: `Browse ${label}`, exact: true }).click();
  }
  await expect(page.getByRole("heading", { name: "Provisional location catalog", exact: true })).toBeVisible();
  expect((await request.get("/api/v1/auth/geography")).status()).toBe(401);
  const tenant = await browser.newContext({ baseURL: "http://127.0.0.1:3000", viewport: { width: 360, height: 800 } });
  try {
    const owner = await tenant.newPage();
    const email = `browser-location-owner-${Date.now()}@example.com`;
    await createViaApi(tenant.request, email, "Synthetic Location Owner");
    await owner.goto(await testMailLink(email, "verify_email"));
    await owner.getByRole("button", { name: "Confirm email" }).click();
    await expect(owner.getByRole("status")).toContainText("Email verified");
    await signIn(owner, email);
    async function mutate(client: APIRequestContext, url: string, data: unknown) {
      const token = (await (await client.get("/api/v1/auth/csrf")).json()).csrf_token;
      return client.post(url, { data, headers: { Origin: "http://127.0.0.1:3000", "X-CSRF-Token": token } });
    }
    expect((await mutate(tenant.request, "/api/v1/auth/landlord-enrollment", { password, acknowledgement: true })).status()).toBe(200);
    const parent = await (await mutate(tenant.request, "/api/v1/landlord/properties", { request_id: crypto.randomUUID(), label: "Synthetic Location Unit", private_address: "Hidden private location address" })).json();
    const api = `/api/v1/landlord/properties/${parent.id}`;
    await owner.goto(`/landlord/properties/${parent.id}/location`);
    await expect(owner.getByTestId("saved-location")).toHaveText("Unknown");
    for (const label of ["Browser Synthetic Country", "Browser Synthetic FCT", "Browser Synthetic Neighborhood", "Browser Synthetic Estate"]) await owner.getByRole("button", { name: `Browse ${label}`, exact: true }).click();
    await owner.getByRole("button", { name: "Select this area", exact: true }).click();
    await owner.route("**/location", async (route) => {
      if (route.request().method() === "POST") { await route.fetch(); await route.abort("failed"); }
      else await route.continue();
    });
    await owner.getByRole("button", { name: "Save provisional area", exact: true }).click();
    await expect(owner.locator("main").getByRole("alert")).toContainText("Reload locations");
    await owner.unroute("**/location");
    await owner.getByRole("button", { name: "Reload locations", exact: true }).click();
    await expect(owner.getByTestId("saved-location")).toContainText("Browser Synthetic Estate");
    const selected = await (await tenant.request.get(`${api}/location`)).json();
    expect(selected.version).toBe(1); expect(selected.property_version).toBe(2); expect(selected.pilot_approved).toBe(false);
    expect((await mutate(tenant.request, "/api/v1/auth/geography", { request_id: crypto.randomUUID(), kind: "country", parent_id: null, label: "Synthetic Injected" })).status()).toBe(403);
    expect((await context.request.get(`${api}/location`)).status()).toBe(403);
    const shell = await tenant.request.get(`/landlord/properties/${parent.id}/location`);
    expect(shell.headers()["cache-control"]).toContain("no-store");
    expect(await shell.text()).not.toContain("Hidden private location address");
    expect(await owner.locator("main").textContent()).not.toContain("Hidden private location address");
    await owner.getByRole("button", { name: "Leave area unknown", exact: true }).click();
    await owner.getByRole("button", { name: "Save provisional area", exact: true }).click();
    await expect(owner.getByTestId("saved-location")).toHaveText("Unknown");
    expect((await mutate(tenant.request, `${api}/archive`, { expected_version: 3 })).status()).toBe(200);
    await owner.getByRole("button", { name: "Reload locations", exact: true }).click();
    await expect(owner.getByRole("region", { name: "Saved property area", exact: true })).toContainText("read-only");
    await expect(owner.getByRole("button", { name: "Save provisional area", exact: true })).toHaveCount(0);
    expect(await owner.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    expect(await owner.evaluate(() => localStorage.length + sessionStorage.length)).toBe(0);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    expect(await page.evaluate(() => localStorage.length + sessionStorage.length)).toBe(0);
    expect((await mutate(tenant.request, "/api/v1/auth/logout", {})).status()).toBe(200);
    await owner.evaluate(() => window.dispatchEvent(new Event("focus")));
    await expect(owner).toHaveURL(/\/login$/);
  } finally { await tenant.close(); }
});

test("preliminary rejection recovers a lost receipt and preserves owner history through explicit resubmission", async ({ page, context, browser, request }) => {
  test.setTimeout(90_000);
  await page.setViewportSize({ width: 360, height: 800 });
  const tenant = await browser.newContext({ baseURL: "http://127.0.0.1:3000", viewport: { width: 360, height: 800 } });
  try {
    const owner = await tenant.newPage();
    const email = `browser-rejection-owner-${Date.now()}@example.com`;
    await createViaApi(tenant.request, email, "Synthetic Triage Owner");
    await owner.goto(await testMailLink(email, "verify_email"));
    await owner.getByRole("button", { name: "Confirm email" }).click();
    await expect(owner.getByRole("status")).toContainText("Email verified");
    await signIn(owner, email);
    async function mutate(client: APIRequestContext, url: string, data: unknown) {
      const token = (await (await client.get("/api/v1/auth/csrf")).json()).csrf_token;
      return client.post(url, { data, headers: { Origin: "http://127.0.0.1:3000", "X-CSRF-Token": token } });
    }
    expect((await mutate(tenant.request, "/api/v1/auth/landlord-enrollment", { password, acknowledgement: true })).status()).toBe(200);
    const parent = await (await mutate(tenant.request, "/api/v1/landlord/properties", { request_id: crypto.randomUUID(), label: "Hidden triage label", property_type: "flat", bedrooms: 0, bathrooms: 1, furnishing: "unfurnished", area_description: "Hidden area description", description: "Hidden draft description", private_address: "Fictional triage private address" })).json();
    const api = `/api/v1/landlord/properties/${parent.id}`;
    const terms = { expected_version: 0, rent_amount_kobo: 200_000_001, rent_period: "year", upfront_periods: 1, available_from: "2026-10-01", no_other_mandatory_charges: true, charges: ["caution_deposit", "service", "agreement", "estate", "utility_deposit"].map((category) => ({ category, purpose: `${category.replaceAll("_", " ")} charge`, amount_kobo: 0, currency: "NGN", mandatory: true, refundability: "non_refundable", frequency: "once", due_before_move_in_kobo: 0, receiving_party: "Hidden recipient value" })) };
    expect((await mutate(tenant.request, `${api}/rental-offer`, terms)).status()).toBe(200);
    expect((await mutate(tenant.request, `${api}/availability`, { state: "available", expected_version: 0, expected_property_version: 1, expected_offer_version: 1 })).status()).toBe(200);
    const reviewPath = `/landlord/properties/${parent.id}/review`;
    await owner.goto(reviewPath);
    await owner.getByRole("button", { name: "Submit for preliminary review", exact: true }).click();
    await expect(owner.getByTestId("review-status")).toHaveText("Submitted for preliminary review");

    const directory = process.env.DWELLGROUND_TEST_MAILBOX;
    if (!directory) throw new Error("Use the isolated browser helper.");
    const invite = JSON.parse(await readFile(path.join(directory, "rejection-staff-invite.json"), "utf8")) as { email: string; bootstrap_token: string };
    await page.goto("/staff-setup");
    await page.getByLabel("Staff email").fill(invite.email);
    await page.getByLabel("Password", { exact: true }).fill("Synthetic browser staff passphrase 2026!");
    await page.getByLabel("Activation token", { exact: true }).fill(invite.bootstrap_token);
    await page.getByRole("button", { name: "Start authenticator setup" }).click();
    const key = await page.getByLabel("Authenticator setup key").textContent();
    await page.getByLabel("Authenticator code", { exact: true }).fill(authenticatorCode(key!));
    await page.getByRole("button", { name: "Confirm authenticator" }).click();
    await page.getByRole("link", { name: "I have saved my codes — continue" }).click();
    await accountItem(page, "Account security");
    await page.getByRole("link", { name: "Preliminary listing triage", exact: true }).click();
    const candidate = page.getByTestId(`candidate-${parent.id}`);
    await candidate.getByRole("button", { name: "Open current checks", exact: true }).click();
    await expect(page.getByRole("button", { name: "Reject this preliminary request", exact: true })).toBeDisabled();
    await page.getByLabel("Operational reason", { exact: true }).selectOption("capacity");
    await page.route("**/reject", async (route) => { await route.fetch(); await route.abort("failed"); });
    await page.getByRole("button", { name: "Reject this preliminary request", exact: true }).click();
    await expect(page.locator("main").getByRole("alert")).toContainText("check the actual outcome");
    await expect(page.getByRole("button", { name: "Reject this preliminary request", exact: true })).toHaveCount(0);
    await page.unroute("**/reject");
    await page.getByRole("button", { name: "Reload candidate queue", exact: true }).click();
    await expect(candidate).toHaveCount(0);
    await owner.getByRole("button", { name: "Reload review checklist", exact: true }).click();
    await expect(owner.getByTestId("review-status")).toHaveText("Preliminary request rejected");
    const summary = owner.getByRole("region", { name: "Recorded preliminary rejection", exact: true });
    await expect(summary).toContainText("Current service capacity");
    await expect(summary).toContainText("Decision on this request");
    await expect(owner.getByRole("button", { name: "Withdraw review request", exact: true })).toHaveCount(0);
    const staffApi = `/api/v1/auth/admin/listing-reviews/${parent.id}`;
    expect((await context.request.get(staffApi)).status()).toBe(404);
    expect((await request.get(staffApi)).status()).toBe(401);
    expect((await tenant.request.get(staffApi)).status()).toBe(403);
    await owner.getByRole("button", { name: "Submit for preliminary review", exact: true }).click();
    await expect(owner.getByTestId("review-status")).toHaveText("Submitted for preliminary review");
    await expect(summary).toContainText("Historical decision on an earlier request");
    const current = await (await tenant.request.get(`${api}/review`)).json();
    expect(current.version).toBe(3);
    expect(current.rejection.is_current_request).toBe(false);
    expect(current.publication_eligible).toBe(false);
    expect(JSON.stringify(current.rejection)).not.toContain("actor_user_id");
    await page.getByRole("button", { name: "Reload candidate queue", exact: true }).click();
    await candidate.getByRole("button", { name: "Open current checks", exact: true }).click();
    await expect(page.getByLabel("Operational reason", { exact: true })).toHaveValue("");
    await page.getByLabel("Operational reason", { exact: true }).selectOption("unsupported_request");
    await page.getByRole("button", { name: "Reject this preliminary request", exact: true }).click();
    await expect(page.getByRole("status")).toContainText("Preliminary request rejected");
    await expect(candidate).toHaveCount(0);
    await owner.getByRole("button", { name: "Reload review checklist", exact: true }).click();
    await expect(owner.getByTestId("review-status")).toHaveText("Preliminary request rejected");
    await expect(summary).toContainText("Unsupported review request");
    const shell = await context.request.get("/account/listing-reviews");
    expect(shell.headers()["cache-control"]).toContain("no-store");
    for (const target of [page, owner]) {
      expect(await target.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
      expect(await target.evaluate(() => localStorage.length + sessionStorage.length)).toBe(0);
    }
    for (const hidden of [email, "Fictional triage private address", "Hidden draft description"]) await expect(page.locator("main")).not.toContainText(hidden);
    expect((await mutate(context.request, "/api/v1/auth/logout", {})).status()).toBe(200);
    await page.evaluate(() => window.dispatchEvent(new Event("focus")));
    await expect(page).toHaveURL(/\/login$/);
  } finally { await tenant.close(); }
});

test("MFA administrator triage preserves private fields, recovers lost actions and returns owner corrections", async ({ page, context, browser, request }) => {
  test.setTimeout(90_000);
  await page.setViewportSize({ width: 360, height: 800 });
  const tenant = await browser.newContext({ baseURL: "http://127.0.0.1:3000", viewport: { width: 360, height: 800 } });
  try {
    const owner = await tenant.newPage();
    const email = `browser-triage-owner-${Date.now()}@example.com`;
    await createViaApi(tenant.request, email, "Synthetic Triage Owner");
    await owner.goto(await testMailLink(email, "verify_email"));
    await owner.getByRole("button", { name: "Confirm email" }).click();
    await expect(owner.getByRole("status")).toContainText("Email verified");
    await signIn(owner, email);
    async function mutate(client: APIRequestContext, url: string, data: unknown) {
      const token = (await (await client.get("/api/v1/auth/csrf")).json()).csrf_token;
      return client.post(url, { data, headers: { Origin: "http://127.0.0.1:3000", "X-CSRF-Token": token } });
    }
    expect((await mutate(tenant.request, "/api/v1/auth/landlord-enrollment", { password, acknowledgement: true })).status()).toBe(200);
    const parent = await (await mutate(tenant.request, "/api/v1/landlord/properties", { request_id: crypto.randomUUID(), label: "Hidden triage label", property_type: "flat", bedrooms: 0, bathrooms: 1, furnishing: "unfurnished", area_description: "Hidden area description", description: "Hidden draft description", private_address: "Fictional triage private address" })).json();
    const api = `/api/v1/landlord/properties/${parent.id}`;
    const terms = { expected_version: 0, rent_amount_kobo: 200_000_001, rent_period: "year", upfront_periods: 1, available_from: "2026-10-01", no_other_mandatory_charges: true, charges: ["caution_deposit", "service", "agreement", "estate", "utility_deposit"].map((category) => ({ category, purpose: `${category.replaceAll("_", " ")} charge`, amount_kobo: 0, currency: "NGN", mandatory: true, refundability: "non_refundable", frequency: "once", due_before_move_in_kobo: 0, receiving_party: "Hidden recipient value" })) };
    expect((await mutate(tenant.request, `${api}/rental-offer`, terms)).status()).toBe(200);
    expect((await mutate(tenant.request, `${api}/availability`, { state: "available", expected_version: 0, expected_property_version: 1, expected_offer_version: 1 })).status()).toBe(200);
    const reviewPath = `/landlord/properties/${parent.id}/review`;
    await owner.goto(reviewPath);
    await owner.getByRole("button", { name: "Submit for preliminary review", exact: true }).click();
    await expect(owner.getByTestId("review-status")).toHaveText("Submitted for preliminary review");

    const directory = process.env.DWELLGROUND_TEST_MAILBOX;
    if (!directory) throw new Error("Use the isolated browser helper.");
    const invite = JSON.parse(await readFile(path.join(directory, "triage-staff-invite.json"), "utf8")) as { email: string; bootstrap_token: string };
    await page.goto("/staff-setup");
    await page.getByLabel("Staff email").fill(invite.email);
    await page.getByLabel("Password", { exact: true }).fill("Synthetic browser staff passphrase 2026!");
    await page.getByLabel("Activation token", { exact: true }).fill(invite.bootstrap_token);
    await page.getByRole("button", { name: "Start authenticator setup" }).click();
    const key = await page.getByLabel("Authenticator setup key").textContent();
    await page.getByLabel("Authenticator code", { exact: true }).fill(authenticatorCode(key!));
    await page.getByRole("button", { name: "Confirm authenticator" }).click();
    await page.getByRole("link", { name: "I have saved my codes — continue" }).click();
    await accountItem(page, "Account security");
    await page.getByRole("link", { name: "Preliminary listing triage", exact: true }).click();
    const candidate = page.getByTestId(`candidate-${parent.id}`);
    await candidate.getByRole("button", { name: "Open current checks", exact: true }).click();
    await expect(page.getByTestId("triage-status")).toHaveText("Current preliminary request");
    for (const hidden of [email, "Hidden triage label", "Hidden area description", "Hidden draft description", "Fictional triage private address", "Hidden recipient value"]) await expect(page.locator("main")).not.toContainText(hidden);
    const staffApi = `/api/v1/auth/admin/listing-reviews/${parent.id}`;
    const staffResult = await context.request.get(staffApi);
    expect(staffResult.headers()["cache-control"]).toContain("no-store");
    expect((await staffResult.json()).publication_eligible).toBe(false);
    expect((await request.get(staffApi)).status()).toBe(401);
    expect((await tenant.request.get(staffApi)).status()).toBe(403);
    expect((await context.request.get(api)).status()).toBe(403);
    await page.getByRole("checkbox", { name: "Amenities", exact: true }).check();
    await page.getByRole("checkbox", { name: "Sharing choices", exact: true }).check();
    await page.route("**/request-changes", async (route) => { await route.fetch(); await route.abort("failed"); });
    await page.getByRole("button", { name: "Request owner corrections", exact: true }).click();
    await expect(page.locator("main").getByRole("alert")).toContainText("Reload current checks");
    await expect(page.getByRole("button", { name: "Request owner corrections", exact: true })).toHaveCount(0);
    await page.unroute("**/request-changes");
    await page.getByRole("button", { name: "Reload current checks", exact: true }).click();
    await expect(page.getByTestId("triage-status")).toHaveText("Changes requested");
    await owner.getByRole("button", { name: "Reload review checklist", exact: true }).click();
    await expect(owner.getByTestId("review-status")).toHaveText("Changes requested");
    await expect(owner.getByRole("region", { name: "Requested owner corrections", exact: true })).toContainText("Sharing choices");
    await owner.getByRole("button", { name: "Submit for preliminary review", exact: true }).click();
    await expect(owner.getByTestId("review-status")).toHaveText("Submitted for preliminary review");
    await expect(owner.getByRole("region", { name: "Requested owner corrections", exact: true })).toContainText("Feedback for an earlier review version");
    await page.getByRole("button", { name: "Reload candidate queue", exact: true }).click();
    await candidate.getByRole("button", { name: "Open current checks", exact: true }).click();
    await expect(page.getByTestId("triage-status")).toHaveText("Current preliminary request");
    expect((await mutate(tenant.request, `${api}/rental-offer`, { ...terms, expected_version: 1, rent_amount_kobo: 200_000_002 })).status()).toBe(200);
    await page.getByRole("checkbox", { name: "Amenities", exact: true }).check();
    await page.getByRole("button", { name: "Request owner corrections", exact: true }).click();
    await expect(page.locator("main").getByRole("alert")).toContainText("Reload current checks");
    await page.getByRole("button", { name: "Reload current checks", exact: true }).click();
    await expect(page.getByTestId("triage-status")).toHaveText("Context changed or no longer ready");
    await expect(page.getByRole("button", { name: "Request owner corrections", exact: true })).toHaveCount(0);
    expect((await mutate(tenant.request, `${api}/archive`, { expected_version: 1 })).status()).toBe(200);
    await page.getByRole("button", { name: "Reload current checks", exact: true }).click();
    await expect(page.locator("main").getByRole("alert")).toContainText("Review candidate not found");
    await page.getByRole("button", { name: "Reload candidate queue", exact: true }).click();
    await expect(candidate).toHaveCount(0);
    const shell = await context.request.get("/account/listing-reviews");
    expect(shell.headers()["cache-control"]).toContain("no-store");
    expect(await shell.text()).not.toContain(email);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    expect(await page.evaluate(() => localStorage.length + sessionStorage.length)).toBe(0);
    expect(await owner.evaluate(() => localStorage.length + sessionStorage.length)).toBe(0);
    expect((await mutate(context.request, "/api/v1/auth/logout", {})).status()).toBe(200);
    await page.evaluate(() => window.dispatchEvent(new Event("focus")));
    await expect(page).toHaveURL(/\/login$/);
  } finally { await tenant.close(); }
});

test("amenities and sharing choices distinguish unknown from no, survive lost acknowledgements and remain private", async ({ page, context, request }) => {
  test.setTimeout(60_000);
  await page.setViewportSize({ width: 360, height: 800 });
  const email = `browser-details-${Date.now()}@example.com`;
  await createViaApi(context.request, email, "Synthetic Details Owner");
  await page.goto(await testMailLink(email, "verify_email"));
  await page.getByRole("button", { name: "Confirm email" }).click();
  await expect(page.getByRole("status")).toContainText("Email verified");
  await signIn(page, email);
  async function mutate(url: string, data: unknown) {
    const token = (await (await context.request.get("/api/v1/auth/csrf")).json()).csrf_token;
    return context.request.post(url, { data, headers: { Origin: "http://127.0.0.1:3000", "X-CSRF-Token": token } });
  }
  expect((await mutate("/api/v1/auth/landlord-enrollment", { password, acknowledgement: true })).status()).toBe(200);
  const parent = await (await mutate("/api/v1/landlord/properties", { request_id: crypto.randomUUID(), label: "Synthetic Details Unit", private_address: "Fictional hidden address" })).json();
  const api = `/api/v1/landlord/properties/${parent.id}`;
  const path = `/landlord/properties/${parent.id}/details`;
  await page.goto(path);
  await expect(page.getByRole("heading", { name: "Amenities and sharing choices", exact: true })).toBeVisible();
  await expect(page.getByTestId("details-status")).toHaveText("Incomplete");
  await expect(page.getByLabel("Water supply", { exact: true })).toHaveValue("unknown");
  await expect(page.getByLabel("Allow phone sharing with an eligible tenant", { exact: true })).toHaveValue("unknown");
  for (const name of ["Water supply", "Electricity connection", "Parking", "Fenced compound", "Security personnel", "Internet connection"]) await page.getByLabel(name, { exact: true }).selectOption("absent");
  for (const name of ["Allow phone sharing with an eligible tenant", "Allow WhatsApp contact sharing with an eligible tenant", "Allow exact-address sharing for a confirmed viewing"]) await page.getByLabel(name, { exact: true }).selectOption("no");
  await page.getByRole("button", { name: "Save amenities and choices", exact: true }).click();
  await expect(page.getByTestId("details-status")).toHaveText("Complete");
  const first = await (await context.request.get(`${api}/details`)).json();
  expect(first.share_phone).toBe(false); expect(first.property_version).toBe(2);
  // A committed write with a lost response must be reloaded, never automatically replayed.
  await page.getByLabel("Allow phone sharing with an eligible tenant", { exact: true }).selectOption("yes");
  await page.route("**/details", async (route) => { if (route.request().method() === "POST") { await route.fetch(); await route.abort("failed"); } else await route.continue(); });
  await page.getByRole("button", { name: "Save amenities and choices", exact: true }).click();
  await expect(page.locator("main").getByRole("alert")).toBeVisible();
  await expect(page.getByRole("button", { name: "Save amenities and choices", exact: true })).toHaveCount(0);
  await page.unroute("**/details");
  await page.getByRole("button", { name: "Reload amenities and choices", exact: true }).click();
  await expect(page.getByLabel("Allow phone sharing with an eligible tenant", { exact: true })).toHaveValue("yes");
  const current = await (await context.request.get(`${api}/details`)).json();
  expect(current.version).toBe(2); expect(current.property_version).toBe(3);
  // Another tab edits the parent: the old form cannot silently overwrite it.
  expect((await mutate(api, { expected_version: 3, label: "Changed synthetic unit", private_address: "Fictional hidden address" })).status()).toBe(200);
  await page.getByRole("button", { name: "Save amenities and choices", exact: true }).click();
  await expect(page.locator("main").getByRole("alert")).toContainText("Reload before saving");
  await page.getByRole("button", { name: "Reload amenities and choices", exact: true }).click();
  await expect(page.getByTestId("details-status")).toHaveText("Complete");
  const result = await context.request.get(`${api}/details`);
  expect(result.headers()["cache-control"]).toContain("no-store");
  expect(await result.text()).not.toContain("Fictional hidden address");
  expect(await result.text()).not.toContain(email);
  expect((await request.get(`${api}/details`)).status()).toBe(401);
  const shell = await context.request.get(path);
  expect(shell.headers()["cache-control"]).toContain("no-store");
  expect(await shell.text()).not.toContain("Fictional hidden address");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  expect(await page.evaluate(() => localStorage.length + sessionStorage.length)).toBe(0);
  expect((await mutate(`${api}/archive`, { expected_version: 4 })).status()).toBe(200);
  await page.reload();
  await expect(page.getByRole("region", { name: "Saved choices", exact: true })).toContainText("read-only");
  await expect(page.getByRole("button", { name: "Save amenities and choices", exact: true })).toHaveCount(0);
  await expect(page.getByLabel("Water supply", { exact: true })).toBeDisabled();
  expect((await mutate("/api/v1/auth/logout", {})).status()).toBeLessThan(300);
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(page).toHaveURL(/\/login$/);
});

test("owner review separates submission from publication, handles lost responses and rejects changed context", async ({ page, context, request }) => {
  test.setTimeout(60_000);
  await page.setViewportSize({ width: 360, height: 800 });
  const email = `browser-review-${Date.now()}@example.com`;
  await createViaApi(context.request, email, "Synthetic Review Owner");
  await page.goto(await testMailLink(email, "verify_email"));
  await page.getByRole("button", { name: "Confirm email" }).click();
  await expect(page.getByRole("status")).toContainText("Email verified");
  await signIn(page, email);
  async function mutate(url: string, data: unknown) {
    const token = (await (await context.request.get("/api/v1/auth/csrf")).json()).csrf_token;
    return context.request.post(url, { data, headers: { Origin: "http://127.0.0.1:3000", "X-CSRF-Token": token } });
  }
  expect((await mutate("/api/v1/auth/landlord-enrollment", { password, acknowledgement: true })).status()).toBe(200);
  const parent = await (await mutate("/api/v1/landlord/properties", { request_id: crypto.randomUUID(), label: "Synthetic Review Unit" })).json();
  const api = `/api/v1/landlord/properties/${parent.id}`;
  const path = `/landlord/properties/${parent.id}/review`;
  await page.goto(path);
  await expect(page.getByRole("heading", { name: "Review checklist", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Submit for preliminary review", exact: true })).toHaveCount(0);
  await expect(page.getByRole("region", { name: "Before preliminary submission", exact: true })).toContainText("Record the number of bedrooms");
  expect((await mutate(api, { expected_version: 1, label: "Synthetic Review Unit", property_type: "flat", bedrooms: 0, bathrooms: 0, furnishing: "unfurnished", area_description: "Fictional locality", description: "Synthetic review description", private_address: "Fictional restricted review address" })).status()).toBe(200);
  const terms = { expected_version: 0, rent_amount_kobo: 200_000_000, rent_period: "year", upfront_periods: 1, available_from: "2026-10-01", no_other_mandatory_charges: true, charges: ["caution_deposit", "service", "agreement", "estate", "utility_deposit"].map((category) => ({ category, purpose: `${category.replaceAll("_", " ")} charge`, amount_kobo: 0, currency: "NGN", mandatory: true, refundability: "non_refundable", frequency: "once", due_before_move_in_kobo: 0, receiving_party: "Not applicable" })) };
  expect((await mutate(`${api}/rental-offer`, terms)).status()).toBe(200);
  expect((await mutate(`${api}/availability`, { state: "available", expected_version: 0, expected_property_version: 2, expected_offer_version: 1 })).status()).toBe(200);
  await page.getByRole("button", { name: "Reload review checklist", exact: true }).click();
  await page.getByRole("button", { name: "Submit for preliminary review", exact: true }).click();
  await expect(page.getByTestId("review-status")).toHaveText("Submitted for preliminary review");
  await expect(page.getByRole("region", { name: "Still required before publication", exact: true })).toContainText("No identity review is recorded");
  expect((await (await context.request.get(`${api}/review`)).json()).publication_eligible).toBe(false);
  await page.getByRole("button", { name: "Withdraw review request", exact: true }).click();
  await expect(page.getByTestId("review-status")).toHaveText("Draft");
  await page.route("**/review/submit", async (route) => { await route.fetch(); await route.abort("failed"); });
  await page.getByRole("button", { name: "Submit for preliminary review", exact: true }).click();
  await expect(page.locator("main").getByRole("alert")).toBeVisible();
  await page.unroute("**/review/submit");
  await page.getByRole("button", { name: "Reload review checklist", exact: true }).click();
  await expect(page.getByTestId("review-status")).toHaveText("Submitted for preliminary review");
  expect((await (await context.request.get(`${api}/review`)).json()).version).toBe(3);
  // Returning to an empty selection after upload/removal must not revive v3.
  const png = await page.evaluate(() => {
    const canvas = document.createElement("canvas"); canvas.width = 20; canvas.height = 12;
    const drawing = canvas.getContext("2d")!; drawing.fillStyle = "#14532d"; drawing.fillRect(0, 0, 20, 12);
    return canvas.toDataURL("image/png").split(",")[1];
  });
  const token = (await (await context.request.get("/api/v1/auth/csrf")).json()).csrf_token;
  const photoResponse = await context.request.post(`${api}/photos/${crypto.randomUUID()}/upload`, { data: Buffer.from(png, "base64"), headers: { Origin: "http://127.0.0.1:3000", "X-CSRF-Token": token, "Content-Type": "application/octet-stream" } });
  expect(photoResponse.status()).toBe(200);
  const photo = await photoResponse.json();
  expect((await mutate(`${api}/photos/${photo.id}/remove`, { expected_version: 1 })).status()).toBe(200);
  expect((await (await context.request.get(`${api}/review`)).json()).reason).toBe("changed");
  expect((await mutate(`${api}/rental-offer`, { ...terms, expected_version: 1, rent_amount_kobo: 200_000_001 })).status()).toBe(200);
  await page.getByRole("button", { name: "Withdraw review request", exact: true }).click();
  await expect(page.locator("main").getByRole("alert")).toContainText("context changed");
  await page.getByRole("button", { name: "Reload review checklist", exact: true }).click();
  await expect(page.getByTestId("review-status")).toHaveText("Draft");
  await expect(page.getByText(/The submitted context changed/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Submit for preliminary review", exact: true })).toHaveCount(0);
  expect((await request.get(`${api}/review`)).status()).toBe(401);
  const shell = await context.request.get(path);
  expect(shell.headers()["cache-control"]).toContain("no-store");
  expect(await shell.text()).not.toContain("Fictional restricted review address");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  expect(await page.evaluate(() => localStorage.length + sessionStorage.length)).toBe(0);
  expect((await mutate(`${api}/archive`, { expected_version: 2 })).status()).toBe(200);
  await page.reload();
  await expect(page.getByTestId("review-status")).toHaveText("Archived");
  await expect(page.getByRole("button", { name: "Withdraw review request", exact: true })).toHaveCount(0);
});

test("private availability supports owner transitions, stale terms, interrupted responses and archive at 360px", async ({ page, context, request }) => {
  await page.setViewportSize({ width: 360, height: 800 });
  const email = `browser-availability-${Date.now()}@example.com`;
  await createViaApi(context.request, email, "Synthetic Availability Owner");
  await page.goto(await testMailLink(email, "verify_email"));
  await page.getByRole("button", { name: "Confirm email" }).click();
  await expect(page.getByRole("status")).toContainText("Email verified");
  await signIn(page, email);
  async function mutate(url: string, data: unknown) {
    const token = (await (await context.request.get("/api/v1/auth/csrf")).json()).csrf_token;
    return context.request.post(url, { data, headers: { Origin: "http://127.0.0.1:3000", "X-CSRF-Token": token } });
  }
  expect((await mutate("/api/v1/auth/landlord-enrollment", { password, acknowledgement: true })).status()).toBe(200);
  const parent = await (await mutate("/api/v1/landlord/properties", { request_id: crypto.randomUUID(), label: "Synthetic Availability Unit" })).json();
  const root = `/api/v1/landlord/properties/${parent.id}`;
  const path = `/landlord/properties/${parent.id}/availability`;
  await page.goto(path);
  await expect(page.getByText("Save rental terms before recording availability.", { exact: true })).toBeVisible();
  expect((await mutate(`${root}/rental-offer`, { expected_version: 0 })).status()).toBe(200);
  await page.getByRole("button", { name: "Reload availability", exact: true }).click();
  await expect(page.getByTestId("availability-status")).toHaveText("Unknown");
  await page.getByRole("button", { name: "Confirm still available", exact: true }).click();
  await expect(page.getByTestId("availability-status")).toHaveText("Available");
  await expect(page.getByText(/Confirmation deadline:/)).toBeVisible();
  await page.getByRole("button", { name: "Mark pending", exact: true }).click();
  await expect(page.getByTestId("availability-status")).toHaveText("Pending");
  await page.getByRole("button", { name: "Confirm still available", exact: true }).click();
  await expect(page.getByTestId("availability-status")).toHaveText("Available");
  expect((await mutate(`${root}/rental-offer`, { expected_version: 1, rent_amount_kobo: 100 })).status()).toBe(200);
  await page.getByRole("button", { name: "Mark pending", exact: true }).click();
  await expect(page.locator("main").getByRole("alert")).toContainText("changed. Reload");
  await expect(page.getByRole("button", { name: "Mark rented", exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "Reload availability", exact: true }).click();
  await expect(page.getByTestId("availability-status")).toHaveText("Unknown");
  await expect(page.getByText(/The property or rental terms changed/)).toBeVisible();
  await page.getByRole("button", { name: "Confirm still available", exact: true }).click();
  await expect(page.getByTestId("availability-status")).toHaveText("Available");
  // Lost acknowledgement: commit once, clear the stale UI, then read the actual server outcome.
  await page.route("**/availability", async (route) => {
    if (route.request().method() === "POST") { await route.fetch(); await route.abort("failed"); }
    else await route.continue();
  });
  await page.getByRole("button", { name: "Mark rented", exact: true }).click();
  await expect(page.locator("main").getByRole("alert")).toBeVisible();
  await page.unroute("**/availability");
  await page.getByRole("button", { name: "Reload availability", exact: true }).click();
  await expect(page.getByTestId("availability-status")).toHaveText("Rented");
  expect((await (await context.request.get(`${root}/availability`)).json()).version).toBe(5);
  await page.getByRole("button", { name: "Withdraw availability", exact: true }).click();
  await expect(page.getByTestId("availability-status")).toHaveText("Withdrawn");
  expect((await request.get(`${root}/availability`)).status()).toBe(401);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  expect(await page.evaluate(() => localStorage.length + sessionStorage.length)).toBe(0);
  const shell = await context.request.get(path);
  expect(shell.headers()["cache-control"]).toContain("no-store");
  expect(await shell.text()).not.toContain("Synthetic Availability Unit");
  expect((await mutate(`${root}/archive`, { expected_version: 1 })).status()).toBe(200);
  await page.reload();
  await expect(page.getByText("This property is archived. Availability is withdrawn and cannot be changed.", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Confirm still available", exact: true })).toHaveCount(0);
});

test("synthetic photos have private processed previews, safe interrupted retries and read-only archive", async ({ page, context, request }) => {
  test.setTimeout(60_000);
  await page.setViewportSize({ width: 360, height: 800 });
  const email = `browser-photos-${Date.now()}@example.com`;
  await createViaApi(context.request, email, "Synthetic Photo Owner");
  await page.goto(await testMailLink(email, "verify_email"));
  await page.getByRole("button", { name: "Confirm email" }).click();
  await expect(page.getByRole("status")).toContainText("Email verified");
  await signIn(page, email);
  async function mutate(url: string, data: unknown) {
    const token = (await (await context.request.get("/api/v1/auth/csrf")).json()).csrf_token;
    return context.request.post(url, { data, headers: { Origin: "http://127.0.0.1:3000", "X-CSRF-Token": token } });
  }
  expect((await mutate("/api/v1/auth/landlord-enrollment", { password, acknowledgement: true })).status()).toBe(200);
  const parent = await (await mutate("/api/v1/landlord/properties", { request_id: crypto.randomUUID(), label: "Synthetic Photo Unit" })).json();
  const photoPath = `/landlord/properties/${parent.id}/photos`;
  await page.goto(photoPath);
  await expect(page.getByTestId("photo-count")).toHaveText("0 of 12 current photos");
  const chooser = page.getByLabel("Choose a photo", { exact: true });
  await chooser.setInputFiles({ name: "fake.png", mimeType: "image/png", buffer: Buffer.from("<svg>not a photo</svg>") });
  await page.getByRole("button", { name: "Upload to private quarantine", exact: true }).click();
  await expect(page.locator("main").getByRole("alert")).toContainText("valid, single-frame");
  const png = await page.evaluate(() => {
    const canvas = document.createElement("canvas"); canvas.width = 20; canvas.height = 12;
    const drawing = canvas.getContext("2d")!; drawing.fillStyle = "#14532d"; drawing.fillRect(0, 0, 20, 12);
    return canvas.toDataURL("image/png").split(",")[1];
  });
  await chooser.setInputFiles({ name: "synthetic-private-name.jpg", mimeType: "image/jpeg", buffer: Buffer.from(png, "base64") });
  // Simulate a successful server commit whose response is lost. Retry must use
  // the same key and original, without creating a second record/file.
  await page.route("**/photos/*/upload", async (route) => { await route.fetch(); await route.abort("failed"); });
  await page.getByRole("button", { name: "Upload to private quarantine", exact: true }).click();
  await expect(page.locator("main").getByRole("alert")).toBeVisible();
  await page.unroute("**/photos/*/upload");
  await page.getByRole("button", { name: "Upload to private quarantine", exact: true }).click();
  await expect(page.locator("main").getByRole("status")).toContainText("Photo saved in private quarantine");
  await expect(page.getByTestId("photo-count")).toHaveText("1 of 12 current photos");
  await expect(page.getByRole("list", { name: "Saved photo records", exact: true })).toContainText("PNG, 20 × 12 pixels");
  await expect(page.getByAltText("Private preview of photo 1", { exact: true })).toBeVisible({ timeout: 15000 });
  await expect.poll(() => page.getByAltText("Private preview of photo 1", { exact: true }).evaluate((element) => (element as HTMLImageElement).complete && (element as HTMLImageElement).naturalWidth > 0)).toBe(true);
  const photos = await (await context.request.get(`/api/v1/landlord/properties/${parent.id}/photos`)).json();
  expect(photos.items).toHaveLength(1); expect(JSON.stringify(photos)).not.toContain("synthetic-private-name");
  expect((await context.request.get(`/api/v1/landlord/properties/${parent.id}/photos/${photos.items[0].id}`)).status()).toBe(404);
  expect((await request.get(`/api/v1/landlord/properties/${parent.id}/photos/${photos.items[0].id}/preview`)).status()).toBe(401);
  await page.getByRole("button", { name: "Remove photo 1", exact: true }).click();
  await expect(page.getByTestId("photo-count")).toHaveText("0 of 12 current photos");
  await expect(page.getByRole("list", { name: "Saved photo records", exact: true })).toContainText("Removed");
  await chooser.setInputFiles({ name: "second.png", mimeType: "image/png", buffer: Buffer.from(png, "base64") });
  await page.getByRole("button", { name: "Upload to private quarantine", exact: true }).click();
  await expect(page.getByTestId("photo-count")).toHaveText("1 of 12 current photos");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  expect(await page.evaluate(() => localStorage.length + sessionStorage.length)).toBe(0);
  const shell = await context.request.get(photoPath);
  expect(shell.headers()["cache-control"]).toContain("no-store");
  expect(shell.headers()["referrer-policy"]).toBe("no-referrer");
  expect(await shell.text()).not.toContain("Synthetic Photo Unit");
  expect((await mutate(`/api/v1/landlord/properties/${parent.id}/archive`, { expected_version: 1 })).status()).toBe(200);
  await page.reload();
  await expect(page.getByText("This property is archived. Photo records are read-only.", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Upload to private quarantine", exact: true })).toHaveCount(0);
  await expect(page.getByRole("list", { name: "Saved photo records", exact: true })).toContainText("Withdrawn");
});

test("password eye supports keyboard reveal, hides on blur and preserves secure form behavior", async ({ page, context }) => {
  await page.setViewportSize({ width: 360, height: 800 });
  const email = `browser-eye-${Date.now()}@example.com`;
  await page.goto("/register");
  await page.getByLabel("Full name", { exact: true }).fill("Synthetic Password Eye Resident");
  await page.getByLabel("Email address", { exact: true }).fill(email);
  const field = page.getByLabel("Password", { exact: true });
  await field.fill(password);
  await expect(field).toHaveAttribute("type", "password");
  await expect(field).toHaveAttribute("autocomplete", "new-password");
  await page.getByRole("button", { name: "Show password", exact: true }).focus();
  await page.keyboard.press("Space");
  await expect(field).toHaveAttribute("type", "text");
  await expect(page.getByRole("button", { name: "Hide password", exact: true })).toHaveAttribute("aria-pressed", "true");
  await expect(field).toHaveValue(password);
  await expect(page).toHaveURL(/\/register$/);
  await page.keyboard.press("Enter");
  await expect(field).toHaveAttribute("type", "password");
  await page.getByRole("button", { name: "Show password", exact: true }).click();
  await page.evaluate(() => window.dispatchEvent(new Event("blur")));
  await expect(field).toHaveAttribute("type", "password");
  await expect(field).toHaveValue(password);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.getByRole("button", { name: "Create account", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Registration received", exact: true })).toBeVisible();
  await signIn(page, email);
  expect((await context.request.get("/api/v1/auth/me")).status()).toBe(200);
  expect(await page.evaluate(() => localStorage.length + sessionStorage.length)).toBe(0);
});

const password = "Synthetic browser passphrase 2026!";

test("PWA manifest, icons and Android/iPhone installation guidance support a deferred browser prompt", async ({ page, context }) => {
  await page.setViewportSize({ width: 360, height: 800 });
  await page.goto("/");
  const manifest = await (await context.request.get("/manifest.webmanifest")).json();
  expect(manifest.name).toBe("DWELLGROUND");
  expect(manifest.display).toBe("standalone");
  expect(manifest.start_url).toBe("/");
  expect(manifest.icons.some((icon: { sizes: string }) => icon.sizes === "192x192")).toBe(true);
  expect(manifest.icons.some((icon: { sizes: string }) => icon.sizes === "512x512")).toBe(true);
  for (const size of [192, 512]) {
    expect(await page.evaluate(async (dimension) => {
      const image = new Image(); image.src = `/icons/dwellground-${dimension}.png`;
      await image.decode(); return [image.naturalWidth, image.naturalHeight];
    }, size)).toEqual([size, size]);
  }
  await page.evaluate(async () => { await navigator.serviceWorker.ready; });
  await page.evaluate(() => {
    const event = new Event("beforeinstallprompt", { cancelable: true });
    Object.defineProperties(event, { prompt: { value: async () => {} }, userChoice: { value: Promise.resolve({ outcome: "dismissed" }) } });
    window.dispatchEvent(event);
  });
  await page.getByRole("link", { name: "Install app", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Android", exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "iPhone", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Install app", exact: true }).click();
  await expect(page.getByRole("status")).toContainText("install later");
  await expect(page.getByText(/secure https:\/\/ web address/)).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  expect((await context.request.get("/sw.js")).headers()["cache-control"]).toContain("no-store");
});

test("offline navigation reveals no account data, caches nothing and never queues API mutations", async ({ page, context }) => {
  const email = `browser-offline-${Date.now()}@example.com`;
  await createViaApi(context.request, email, "Synthetic Offline Privacy Resident");
  await signIn(page, email);
  await page.evaluate(async () => { await navigator.serviceWorker.ready; });
  await expect.poll(() => page.evaluate(() => Boolean(navigator.serviceWorker.controller))).toBe(true);
  await context.setOffline(true);
  try {
    const response = await page.goto("/account");
    expect(response?.status()).toBe(503);
    await expect(page.getByRole("heading", { name: "You’re offline" })).toBeVisible();
    expect(await page.locator("body").innerText()).not.toContain(email);
    expect(await page.locator("body").innerText()).not.toContain("Synthetic Offline Privacy Resident");
    expect(await page.evaluate(async () => {
      try { await fetch("/api/v1/auth/me"); return "unexpected-response"; } catch { return "network-failure"; }
    })).toBe("network-failure");
    expect(await page.evaluate(async () => {
      try { await fetch("/api/v1/auth/logout", { method: "POST" }); return "unexpected-response"; } catch { return "network-failure"; }
    })).toBe("network-failure");
    expect(await page.evaluate(() => caches.keys())).toEqual([]);
    expect(await page.evaluate(() => indexedDB.databases())).toEqual([]);
  } finally { await context.setOffline(false); }
  await page.goto("/account");
  await expect(page.getByText(email, { exact: true })).toBeVisible();
  expect((await context.request.get("/api/v1/auth/me")).status()).toBe(200);
});

test("email request explains real inboxes are disconnected and links to token-free local help", async ({ page }) => {
  await page.goto("/verify-email");
  await expect(page.getByRole("note", { name: "Local email delivery" })).toContainText("Nothing is sent to Gmail");
  await page.getByLabel("Email address", { exact: true }).fill("unused-synthetic-name@gmail.com");
  await page.getByRole("button", { name: "Request link", exact: true }).click();
  await expect(page.getByRole("status")).toContainText("If this account is eligible");
  await page.getByRole("link", { name: "I can’t find the email — show me how", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Find your test email" })).toBeVisible();
  await expect(page.getByText("founder@example.com", { exact: true })).toBeVisible();
  await expect(page.getByText(/scripts\/open_test_mail.py/)).toBeVisible();
  expect(page.url()).not.toContain("token");
});

test("existing sessions offer account access and explicit account switching on login and registration", async ({ page, context }) => {
  const email = `browser-existing-${Date.now()}@example.com`;
  await createViaApi(context.request, email, "Synthetic Existing Session");
  await signIn(page, email, true);
  await page.goto("/login");
  await expect(page.getByRole("heading", { name: "You’re already signed in" })).toBeVisible();
  await expect(page.getByLabel("Email address", { exact: true })).toHaveCount(0);
  await page.getByRole("link", { name: "Continue to your account", exact: true }).click();
  await expect(page.getByText(email, { exact: true })).toBeVisible();
  await page.goto("/register");
  await expect(page.getByRole("heading", { name: "You’re already signed in" })).toBeVisible();
  await page.getByRole("button", { name: "Sign out to use another account", exact: true }).click();
  await expect(page).toHaveURL(/\/login$/);
  await expect(page.getByLabel("Email address", { exact: true })).toHaveValue("");
  expect((await context.request.get("/api/v1/auth/me")).status()).toBe(401);
  const other = `browser-switch-${Date.now()}@example.com`;
  await createViaApi(context.request, other, "Synthetic Switched Session");
  await signIn(page, other);
  await expect(page.getByText(other, { exact: true })).toBeVisible();
  expect(await page.evaluate(() => localStorage.length + sessionStorage.length)).toBe(0);
});

test("a session started in another tab is handled without discarding or replacing it", async ({ page, context }) => {
  const email = `browser-race-${Date.now()}@example.com`;
  await createViaApi(context.request, email, "Synthetic Concurrent Session");
  const checked = page.waitForResponse((response) => response.url().endsWith("/api/v1/auth/me") && response.status() === 401);
  await page.goto("/login");
  await checked;
  const bootstrap = await context.request.get("/api/v1/auth/csrf");
  const { csrf_token: token } = await bootstrap.json();
  expect((await context.request.post("/api/v1/auth/login", {
    headers: { Origin: "http://127.0.0.1:3000", "X-CSRF-Token": token },
    data: { email, password, remember_me: false },
  })).status()).toBe(200);
  await page.getByLabel("Email address", { exact: true }).fill("different-synthetic@example.com");
  await page.getByLabel("Password", { exact: true }).fill("Unused synthetic password");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("heading", { name: "You’re already signed in" })).toBeVisible();
  await page.getByRole("link", { name: "Continue to your account", exact: true }).click();
  await expect(page.getByText(email, { exact: true })).toBeVisible();
});

// Decision 207: rare account items sit under "More" for ordinary accounts; staff see them directly.
async function accountItem(page: Page, name: string, role: "link" | "button" = "link") {
  await page.getByRole("button", { name: "Sign out", exact: true }).waitFor();
  const more = page.locator("details[data-more]");
  if (await more.count() && !(await more.evaluate((element) => (element as HTMLDetailsElement).open))) await more.locator("summary").click();
  await page.getByRole(role, { name, exact: true }).click();
}

async function createViaApi(request: APIRequestContext, email: string, fullName: string) {
  const bootstrap = await request.get("/api/v1/auth/csrf");
  expect(bootstrap.status()).toBe(200);
  const { csrf_token: token } = await bootstrap.json();
  const response = await request.post("/api/v1/auth/register", {
    headers: { Origin: "http://127.0.0.1:3000", "X-CSRF-Token": token },
    data: { full_name: fullName, email, password },
  });
  expect(response.status()).toBe(202);
}

async function signIn(page: Page, email: string, remember = false) {
  await page.goto("/login");
  await page.getByLabel("Email address").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  // SRS-A-006: ticked by default, so tests that want a short session untick it.
  if (remember) await page.getByLabel("Remember me").check();
  else await page.getByLabel("Remember me").uncheck();
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page).toHaveURL(/\/account$/);
  await expect(page.getByRole("heading", { name: "Your account" })).toBeVisible();
}

test("home page explains each choice and the listing goal guides sign-up without being sent", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 800 });
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "What would you like to do?", exact: true })).toBeVisible();
  for (const name of ["Rent a home", "List my house for rent", "Learn about an area"]) {
    await expect(page.getByRole("heading", { name, exact: true })).toBeVisible();
  }
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.getByRole("link", { name: "Create account", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Create your account", exact: true })).toBeVisible();
  await expect(page.getByText("Then you can list your house.")).toHaveCount(0);
  await page.goto("/");
  await page.getByRole("link", { name: "Start listing", exact: true }).click();
  await expect(page).toHaveURL(/\/register\?for=landlord$/);
  await expect(page.getByText(/Then you can list your house\./)).toBeVisible();
  const email = `browser-goal-${Date.now()}@example.com`;
  const sent = page.waitForRequest((request) => request.url().endsWith("/api/v1/auth/register") && request.method() === "POST");
  await page.getByLabel("Full name").fill("Synthetic Listing Owner");
  await page.getByLabel("Email address").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Create account", exact: true }).click();
  expect(Object.keys(JSON.parse((await sent).postData() ?? "{}")).sort()).toEqual(["email", "full_name", "password"]);
  await expect(page.getByRole("heading", { name: "Next steps to list your house", exact: true })).toBeVisible();
  await page.getByRole("link", { name: "Continue to sign in", exact: true }).click();
  await expect(page).toHaveURL(/\/login\?for=landlord$/);
  await page.getByLabel("Email address").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page).toHaveURL(/\/account\/landlord$/);
  await expect(page.getByRole("heading", { name: "List a house for rent", exact: true })).toBeVisible();
  await expect(page.getByText(/Verify your email first/)).toBeVisible();
});

test("home page offers Google sign-in under Create account when Google is on", async ({ page }) => {
  // Google is off on the test servers, so the status answer is stood in for here.
  await page.route("**/api/v1/auth/google", (route) => route.fulfill({ json: { enabled: true, linked: false, has_password: false } }));
  await page.setViewportSize({ width: 375, height: 667 });
  await page.goto("/");
  const google = page.getByRole("link", { name: "Continue with Google", exact: true });
  await expect(google).toHaveAttribute("href", "/api/v1/auth/google/start?purpose=sign_in");
  const create = await page.getByRole("link", { name: "Create account", exact: true }).boundingBox();
  const button = await google.boundingBox();
  const menu = await page.getByRole("navigation", { name: "Main" }).boundingBox();
  expect(button!.y).toBeGreaterThan(create!.y);
  expect(button!.y + button!.height).toBeLessThanOrEqual(menu!.y);
});

test("owners list a ready house through the honesty pop-up and can take it down (SRS-A-003)", async ({ page }) => {
  // The listing rules are covered by the backend tests; the answers are stood in for here.
  const id = "11111111-2222-4333-8444-555555555555";
  const checks = ["Active account with a confirmed email", "Confirmed phone number", "At least one photo"].map((label, index) => ({ key: `k${index}`, label, status: "complete", issues: [] }));
  const base = { property_id: id, reasons: [], checks, declaration: "I confirm this is my house, or I am allowed to rent it out, and that the details are true. I understand that fake listings are removed and the account is banned.", listed_at: null, removed_reason: null, server_time: "2026-11-24T10:00:00Z" };
  const ready = { ...base, version: 0, state: "not_listed", published: false, can_publish: true, can_unpublish: false };
  const listed = { ...base, version: 1, state: "listed", published: true, can_publish: false, can_unpublish: true, listed_at: "2026-11-24T10:00:00Z" };
  const unlisted = { ...base, version: 2, state: "unlisted", published: false, can_publish: true, can_unpublish: false };
  let current: object = ready;
  const bodies: unknown[] = [];
  await page.route("**/api/v1/auth/csrf", (route) => route.fulfill({ json: { csrf_token: "stand-in" } }));
  await page.route(`**/api/v1/landlord/properties/${id}/listing**`, async (route) => {
    const url = route.request().url();
    if (route.request().method() === "POST") {
      bodies.push(route.request().postDataJSON());
      current = url.endsWith("/publish") ? listed : unlisted;
    }
    await route.fulfill({ json: current });
  });
  await page.setViewportSize({ width: 360, height: 740 });
  await page.goto(`/landlord/properties/${id}/publish`);
  await expect(page.getByRole("heading", { name: "List your house", exact: true })).toBeVisible();
  await expect(page.getByText("Everything is ready")).toBeVisible();
  await page.getByRole("button", { name: "List my house", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Before you list" });
  await expect(dialog).toBeVisible();
  await expect(dialog.getByText(/fake listings are removed and the account is banned/)).toBeVisible();
  const confirm = dialog.getByRole("button", { name: "List my house now" });
  await expect(confirm).toBeDisabled();
  await dialog.getByRole("button", { name: "Cancel" }).click();
  await expect(dialog).toBeHidden();
  expect(bodies).toEqual([]);
  await page.getByRole("button", { name: "List my house", exact: true }).click();
  await dialog.getByLabel("I confirm").check();
  await confirm.click();
  await expect(page.getByRole("status").filter({ hasText: "Your house is listed. Tenants can see it now." })).toBeVisible();
  await expect(page.getByTestId("listing-status")).toContainText("Listed. Tenants can see your house.");
  expect(bodies).toEqual([{ expected_version: 0, confirmed: true }]);
  await page.getByRole("button", { name: "Take my house off DWELLGROUND" }).click();
  await expect(page.getByTestId("listing-status")).toContainText("Not listed yet.");
  expect(bodies.at(-1)).toEqual({ expected_version: 1 });
});

test("sign-in fits one small phone screen and keeps staff codes on the staff page (decision 208)", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 667 });
  await page.goto("/login");
  await expect(page.getByLabel(/Staff authenticator/)).toHaveCount(0);
  await expect(page.getByLabel("Remember me")).toBeVisible();
  const links = await page.getByRole("link", { name: "Staff", exact: true }).boundingBox();
  const menu = await page.getByRole("navigation", { name: "Main" }).boundingBox();
  expect(links!.y + links!.height).toBeLessThanOrEqual(menu!.y);
  expect(await page.evaluate(() => window.scrollY)).toBe(0);
  await page.getByRole("link", { name: "Staff", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Staff sign in", exact: true })).toBeVisible();
  await expect(page.getByLabel("Staff authenticator or backup code")).toBeVisible();
  await expect(page.getByRole("link", { name: "Continue with Google" })).toHaveCount(0);
  await expect(page.getByLabel("Remember me")).toHaveCount(0);
  // After Google finds an existing password account, the page still fits one screen.
  await page.route("**/api/v1/auth/google", (route) => route.fulfill({ json: { enabled: true, linked: false, has_password: false } }));
  await page.goto("/login?google=exists");
  await expect(page.locator("main").getByRole("alert")).toContainText("This email already has an account.");
  const staffLink = await page.getByRole("link", { name: "Staff", exact: true }).boundingBox();
  const bar = await page.getByRole("navigation", { name: "Main" }).boundingBox();
  expect(staffLink!.y + staffLink!.height).toBeLessThanOrEqual(bar!.y);
  expect(await page.evaluate(() => window.scrollY)).toBe(0);
});

test("sign-up fits one small phone screen above the bottom menu", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 667 });
  await page.goto("/register");
  await expect(page.getByText("At least 8 characters")).toBeVisible();
  const button = await page.getByRole("button", { name: "Create account", exact: true }).boundingBox();
  const terms = await page.getByText(/By creating an account you agree/).boundingBox();
  const menu = await page.getByRole("navigation", { name: "Main" }).boundingBox();
  expect(button && terms && menu).toBeTruthy();
  expect(terms!.y + terms!.height).toBeLessThanOrEqual(menu!.y);
  expect(await page.evaluate(() => window.scrollY)).toBe(0);
});

test("mobile registration, generic failure, private account, logout, and anonymous redirect", async ({ page, context }) => {
  const email = `browser-main-${Date.now()}@example.com`;
  await page.goto("/account");
  await expect(page).toHaveURL(/\/login$/);
  await page.goto("/register");
  // SRS-A-002: Google sign-in stays hidden until the founder configures a Google client.
  expect((await (await context.request.get("/api/v1/auth/google")).json()).enabled).toBe(false);
  await expect(page.getByRole("link", { name: "Continue with Google" })).toHaveCount(0);
  await page.getByLabel("Full name").fill("Synthetic Browser Resident");
  await page.getByLabel("Email address").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Create account", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Registration received" })).toBeVisible();
  await page.getByRole("link", { name: "Continue to sign in" }).click();
  await expect(page.getByLabel("Remember me")).toBeChecked();
  await expect(page.getByText("Untick on a shared phone or computer.")).toBeVisible();
  await page.getByLabel("Email address").fill(email);
  await page.getByLabel("Password", { exact: true }).fill("Incorrect synthetic password");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.locator("form").getByRole("alert")).toContainText("Email or password is incorrect.");
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page).toHaveURL(/\/account$/);
  await expect(page.getByText(email, { exact: true })).toBeVisible();
  await expect(page.getByText("Email unverified · Phone unverified", { exact: true })).toBeVisible();
  const cookie = (await context.cookies()).find((item) => item.name === "dwellground_session");
  // SRS-A-006: signing in with the box left ticked keeps the person signed in for 30 days.
  expect(Boolean(cookie?.httpOnly && cookie.sameSite === "Lax" && cookie.expires > Date.now() / 1000 + 29 * 86400)).toBe(true);
  expect(await page.evaluate(() => document.cookie.includes("dwellground_session"))).toBe(false);
  expect(await page.evaluate(() => localStorage.length + sessionStorage.length)).toBe(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.getByRole("button", { name: "Sign out", exact: true }).click();
  await expect(page).toHaveURL(/\/login$/);
  expect((await context.request.get("/api/v1/auth/me")).status()).toBe(401);
  await page.goto("/account");
  await expect(page).toHaveURL(/\/login$/);
});

test("Remember Me and sign out everywhere revoke a second browser context", async ({ browser, page, context }) => {
  const email = `browser-all-${Date.now()}@example.com`;
  await createViaApi(context.request, email, "Synthetic Multi Device");
  await signIn(page, email, true);
  const cookie = (await context.cookies()).find((item) => item.name === "dwellground_session");
  expect(Boolean(cookie && cookie.expires > Date.now() / 1000 + 29 * 86400)).toBe(true);
  const other = await browser.newContext({ baseURL: "http://127.0.0.1:3000" });
  try {
    const second = await other.newPage();
    await signIn(second, email);
    await expect(second.getByText(email, { exact: true })).toBeVisible();
    await accountItem(page, "Sign out everywhere", "button");
    await expect(page).toHaveURL(/\/login$/);
    expect((await other.request.get("/api/v1/auth/me")).status()).toBe(401);
    await second.reload();
    await expect(second).toHaveURL(/\/login$/);
  } finally {
    await other.close();
  }
});

test("profile text is escaped, account HTML has no private data, and cross-origin logout is denied", async ({ page, context }) => {
  const email = `browser-text-${Date.now()}@example.com`;
  const name = "<img src=x onerror=window.__dwellgroundXss=1>";
  await createViaApi(context.request, email, name);
  await signIn(page, email);
  await expect(page.getByText(name, { exact: true })).toBeVisible();
  expect(await page.evaluate(() => "__dwellgroundXss" in window)).toBe(false);
  const shell = await context.request.get("/account");
  expect((await shell.text()).includes(email)).toBe(false);
  const tokenResponse = await context.request.get("/api/v1/auth/csrf");
  const { csrf_token: token } = await tokenResponse.json();
  const denied = await context.request.post("/api/v1/auth/logout", {
    data: {}, headers: { Origin: "https://evil.invalid", "X-CSRF-Token": token },
  });
  expect(denied.status()).toBe(403);
  expect((await context.request.get("/api/v1/auth/me")).status()).toBe(200);
});

async function testMailLink(email: string, purpose: string) {
  const directory = process.env.DWELLGROUND_TEST_MAILBOX;
  if (!directory) throw new Error("Use scripts/browser_check.py for the guarded test mailbox.");
  const files = await readdir(directory);
  const items = await Promise.all(files.filter((file) => file.endsWith(".json")).map(async (file) => JSON.parse(await readFile(path.join(directory, file), "utf8")) as { recipient: string; purpose: string; link: string; created_at: string }));
  const matches = items.filter((item) => item.recipient === email && item.purpose === purpose).sort((a, b) => a.created_at.localeCompare(b.created_at));
  if (!matches.length) throw new Error("Expected local test message was not written.");
  return matches[matches.length - 1].link;
}

test("verification link and recovery revoke other devices without automatic login", async ({ browser, page, context }) => {
  const email = `browser-recovery-${Date.now()}@example.com`;
  const changedPassword = "Changed browser synthetic passphrase 2026!";
  await createViaApi(context.request, email, "Synthetic Recovery Resident");
  const verifyLink = await testMailLink(email, "verify_email");
  await page.goto(verifyLink);
  await expect(page).toHaveURL(/\/verify-email$/);
  // Loading a link does not consume it; confirmation requires an explicit POST.
  await page.getByRole("button", { name: "Confirm email" }).click();
  await expect(page.getByRole("status")).toContainText("Email verified");
  await signIn(page, email, true);
  await expect(page.getByText("Email verified · Phone unverified", { exact: true })).toBeVisible();
  const other = await browser.newContext({ baseURL: "http://127.0.0.1:3000" });
  try {
    const recovery = await other.newPage();
    await recovery.goto("/login");
    await recovery.getByRole("link", { name: "Forgot password?" }).click();
    // Both pages have an email field; wait for the destination before filling.
    await expect(recovery).toHaveURL(/\/forgot-password$/);
    await expect(recovery.getByRole("heading", { name: "Forgot your password?", exact: true })).toBeVisible();
    await recovery.getByLabel("Email address").fill(email);
    await recovery.getByRole("button", { name: "Request link" }).click();
    await expect(recovery.getByRole("status")).toContainText("If this account is eligible");
    const resetLink = await testMailLink(email, "reset_password");
    const shell = await other.request.get("/reset-password");
    expect(shell.headers()["referrer-policy"]).toBe("no-referrer");
    expect(shell.headers()["cache-control"]).toContain("no-store");
    expect((await shell.text()).includes(new URL(resetLink).hash)).toBe(false);
    await recovery.goto(resetLink);
    await expect(recovery).toHaveURL(/\/reset-password$/);
    await recovery.getByLabel("New password", { exact: true }).fill(changedPassword);
    await recovery.getByLabel("Confirm new password", { exact: true }).fill("Mismatched synthetic passphrase");
    await recovery.getByRole("button", { name: "Show new password", exact: true }).click();
    await expect(recovery.getByLabel("New password", { exact: true })).toHaveAttribute("type", "text");
    await expect(recovery.getByLabel("Confirm new password", { exact: true })).toHaveAttribute("type", "password");
    await recovery.getByRole("button", { name: "Show password confirmation", exact: true }).click();
    await expect(recovery.getByLabel("Confirm new password", { exact: true })).toHaveAttribute("type", "text");
    await recovery.getByRole("button", { name: "Hide new password", exact: true }).click();
    await recovery.getByRole("button", { name: "Hide password confirmation", exact: true }).click();
    await recovery.getByRole("button", { name: "Reset password", exact: true }).click();
    await expect(recovery.locator("form").getByRole("alert")).toHaveText("The passwords must match.");
    await recovery.getByLabel("Confirm new password", { exact: true }).fill(changedPassword);
    await recovery.getByRole("button", { name: "Reset password", exact: true }).click();
    await expect(recovery.getByRole("status")).toContainText("Password reset. Sign in");
    expect((await other.request.get("/api/v1/auth/me")).status()).toBe(401);
    expect((await context.request.get("/api/v1/auth/me")).status()).toBe(401);
    await recovery.goto(resetLink);
    await recovery.getByLabel("New password", { exact: true }).fill(changedPassword);
    await recovery.getByLabel("Confirm new password", { exact: true }).fill(changedPassword);
    await recovery.getByRole("button", { name: "Reset password", exact: true }).click();
    await expect(recovery.locator("form").getByRole("alert")).toContainText("invalid or expired");
    await recovery.goto("/login");
    await recovery.getByLabel("Email address").fill(email);
    await recovery.getByLabel("Password", { exact: true }).fill(changedPassword);
    await recovery.getByRole("button", { name: "Sign in", exact: true }).click();
    await expect(recovery).toHaveURL(/\/account$/);
    await expect(recovery.getByText("Email verified · Phone unverified", { exact: true })).toBeVisible();
    expect(await recovery.evaluate(() => localStorage.length + sessionStorage.length)).toBe(0);
    expect(await recovery.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    await page.reload();
    await expect(page).toHaveURL(/\/login$/);
  } finally {
    await other.close();
  }
});

test("missing reset links and unknown-account recovery show safe usable screens", async ({ page }) => {
  await page.goto("/reset-password");
  await expect(page.locator("main").getByRole("alert")).toContainText("This link is missing");
  await page.getByRole("link", { name: "Request a reset link" }).click();
  await page.getByLabel("Email address").fill(`not-registered-${Date.now()}@example.com`);
  await page.getByRole("button", { name: "Request link" }).click();
  await expect(page.getByRole("status")).toContainText("If this account is eligible");
  await page.goto("/verify-email");
  await page.getByLabel("Email address").fill(`not-registered-${Date.now()}@example.com`);
  await page.getByRole("button", { name: "Request link" }).click();
  await expect(page.getByRole("status")).toContainText("If this account is eligible");
});

async function localPhoneCode(phone: string) {
  const directory = process.env.DWELLGROUND_TEST_SMS_MAILBOX;
  if (!directory) throw new Error("Use the guarded browser helper for SMS checks.");
  const files = await readdir(directory);
  const items = await Promise.all(files.filter((file) => file.endsWith(".json")).map(async (file) => JSON.parse(await readFile(path.join(directory, file), "utf8")) as { recipient: string; code: string; created_at: string }));
  const matches = items.filter((item) => item.recipient === phone).sort((a, b) => a.created_at.localeCompare(b.created_at));
  if (!matches.length) throw new Error("Expected local SMS test message is missing.");
  return matches[matches.length - 1].code;
}

test("phone verification needs only the number and the texted code, persists failed attempts, and updates only the own account (decision 235)", async ({ page, context }) => {
  const email = `browser-phone-${Date.now()}@example.com`;
  const phone = "+447700900789";
  await createViaApi(context.request, email, "Synthetic Phone Resident");
  await page.goto(await testMailLink(email, "verify_email"));
  await page.getByRole("button", { name: "Confirm email" }).click();
  await expect(page.getByRole("status")).toContainText("Email verified");
  await signIn(page, email);
  await page.getByRole("link", { name: "Verify your phone", exact: true }).click();
  // No password, Google button or "confirm it's you" step (decision 235).
  await expect(page.getByLabel("Phone number", { exact: true })).toBeVisible();
  await expect(page.getByLabel("Current password")).toHaveCount(0);
  await expect(page.getByText("First, confirm it’s you")).toHaveCount(0);
  await page.getByLabel("Phone number", { exact: true }).fill("+2348012345678");
  await page.getByRole("button", { name: "Request code", exact: true }).click();
  await expect(page.locator("main").getByRole("alert")).toContainText("Text-message checks are not open yet");
  await page.getByLabel("Phone number", { exact: true }).fill(phone);
  await page.getByRole("button", { name: "Request code", exact: true }).click();
  await expect(page.getByLabel("Verification code")).toBeVisible();
  // Decision 238: a countdown instead of an error when asking again too soon.
  await expect(page.getByRole("button", { name: /^Request another code in 0:[0-5][0-9]$|^Request another code in 1:00$/ })).toBeDisabled();
  const code = await localPhoneCode(phone);
  expect(code).toMatch(/^[0-9]{6}$/);
  const wrong = code.slice(0, -1) + String((Number(code.slice(-1)) + 1) % 10);
  await page.getByLabel("Verification code").fill(wrong);
  await page.getByRole("button", { name: "Confirm phone", exact: true }).click();
  await expect(page.locator("main").getByRole("alert")).toContainText("invalid or unavailable");
  await expect(page.getByText(/4 attempts remaining/)).toBeVisible();
  await page.reload();
  await expect(page.getByText(/4 attempts remaining/)).toBeVisible();
  const shell = await context.request.get("/verify-phone");
  expect(shell.headers()["cache-control"]).toContain("no-store");
  expect((await shell.text()).includes(phone)).toBe(false);
  // Decision 238: after confirming, the page goes back where the person came from.
  await page.goto(`/verify-phone?next=${encodeURIComponent("/account")}`);
  await page.getByLabel("Verification code").fill(code);
  await page.getByRole("button", { name: "Confirm phone", exact: true }).click();
  await expect(page).toHaveURL(/\/account$/);
  await expect(page.getByText("Email verified · Phone verified", { exact: true })).toBeVisible();
  await page.goto("/verify-phone");
  await expect(page.getByText(`Phone verified: ${phone}`, { exact: true })).toBeVisible();
  await expect(page.getByLabel("Verification code")).toHaveCount(0);
  expect(await page.evaluate(() => localStorage.length + sessionStorage.length)).toBe(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

test("phone page redirects guests and guides accounts with unverified email", async ({ page, context }) => {
  await page.goto("/verify-phone");
  await expect(page).toHaveURL(/\/login$/);
  const email = `browser-phone-unverified-${Date.now()}@example.com`;
  await createViaApi(context.request, email, "Synthetic Unverified Resident");
  await signIn(page, email);
  await page.getByRole("link", { name: "Verify your phone", exact: true }).click();
  await expect(page.getByText(/Verify your email first/)).toBeVisible();
  await expect(page.getByRole("link", { name: "Verify email", exact: true })).toBeVisible();
  await expect(page.getByLabel("Phone number", { exact: true })).toHaveCount(0);
});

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

test("staff setup, mandatory MFA, backup-code replay protection and guarded audit", async ({ page, context }) => {
  const directory = process.env.DWELLGROUND_TEST_MAILBOX;
  if (!directory) throw new Error("Use the isolated browser helper.");
  const invite = JSON.parse(await readFile(path.join(directory, "staff-invite.json"), "utf8")) as { email: string; bootstrap_token: string };
  const staffPassword = "Synthetic browser staff passphrase 2026!";
  await page.goto("/login?staff=1");
  await page.getByLabel("Email address").fill(invite.email);
  await page.getByLabel("Password", { exact: true }).fill(staffPassword);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.locator("form").getByRole("alert")).toContainText("Email or password is incorrect");
  await page.getByRole("link", { name: "Set up an authenticator" }).click();
  await page.getByLabel("Staff email").fill(invite.email);
  await page.getByLabel("Password", { exact: true }).fill(staffPassword);
  await page.getByLabel("Activation token", { exact: true }).fill(invite.bootstrap_token);
  await page.getByRole("button", { name: "Start authenticator setup" }).click();
  const key = await page.getByLabel("Authenticator setup key").textContent();
  expect(Boolean(key)).toBe(true);
  expect((await context.request.get("/api/v1/auth/me")).status()).toBe(401);
  await page.getByLabel("Authenticator code", { exact: true }).fill(authenticatorCode(key!));
  await page.getByRole("button", { name: "Confirm authenticator" }).click();
  await expect(page.getByRole("status")).toContainText("Authenticator confirmed");
  const backup = await page.getByRole("list", { name: "Backup codes" }).locator("li").first().textContent();
  expect(Boolean(backup && backup.length === 32)).toBe(true);
  await page.getByRole("link", { name: "I have saved my codes — continue" }).click();
  await expect(page.getByText(invite.email, { exact: true })).toBeVisible();
  await accountItem(page, "Account security");
  await expect(page.getByText(/Staff MFA is active/)).toBeVisible();
  await page.getByRole("button", { name: "View authentication audit" }).click();
  await expect(page.locator("main li")).not.toHaveCount(0);
  expect((await context.request.get("/api/v1/auth/security")).ok()).toBe(true);
  await page.getByRole("link", { name: "Back to account" }).click();
  await page.getByRole("button", { name: "Sign out", exact: true }).click();
  await expect(page).toHaveURL(/\/login\?staff=1$/);
  await page.getByLabel("Email address").fill(invite.email);
  await page.getByLabel("Password", { exact: true }).fill(staffPassword);
  await page.getByLabel("Staff authenticator or backup code").fill(backup!);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page).toHaveURL(/\/account$/);
  expect((await context.cookies()).find((cookie) => cookie.name === "dwellground_session")?.expires).toBe(-1);
  expect(await page.evaluate(() => localStorage.length + sessionStorage.length)).toBe(0);
  await page.getByRole("button", { name: "Sign out", exact: true }).click();
  await expect(page).toHaveURL(/\/login\?staff=1$/);
  await page.getByLabel("Email address").fill(invite.email);
  await page.getByLabel("Password", { exact: true }).fill(staffPassword);
  await page.getByLabel("Staff authenticator or backup code").fill(backup!);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.locator("form").getByRole("alert")).toContainText("Email or password is incorrect");
});

test("ordinary accounts cannot access staff authentication audit", async ({ page, context }) => {
  const email = `browser-permissions-${Date.now()}@example.com`;
  await createViaApi(context.request, email, "Synthetic Ordinary Resident");
  await signIn(page, email);
  expect((await context.request.get("/api/v1/auth/security/audit")).status()).toBe(403);
  await accountItem(page, "Account security");
  await expect(page.getByText("You are signed in with an ordinary account.", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "View authentication audit" })).toHaveCount(0);
});

test("closure requires password confirmation, closes access on every device and can be reopened within 30 days", async ({ page, context, browser }) => {
  const email = `browser-closure-${Date.now()}@example.com`;
  await createViaApi(context.request, email, "Synthetic Closure Resident");
  await signIn(page, email);
  const other = await browser.newContext({ baseURL: "http://127.0.0.1:3000" });
  try {
    const second = await other.newPage();
    await signIn(second, email, true);
    // F29: download a copy of your own data first; the password is required.
    await accountItem(page, "Your data and privacy");
    await page.getByLabel("Current password").fill(password);
    const downloading = page.waitForEvent("download");
    await page.getByRole("button", { name: "Download my data", exact: true }).click();
    const download = await downloading;
    expect(download.suggestedFilename()).toBe("dwellground-my-data.json");
    const exported = JSON.parse(await readFile((await download.path())!, "utf8"));
    expect(exported.account.email).toBe(email);
    await expect(page.getByRole("status")).toContainText("Your data file has been downloaded");
    await page.getByRole("link", { name: "how long we keep data", exact: true }).click();
    await expect(page.getByRole("list", { name: "Retention schedule" })).toContainText("Closed accounts");
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Privacy notice");
    await expect(page.locator("main")).toContainText("NGU Top Products and Services");
    await page.getByRole("link", { name: "terms of use", exact: true }).click();
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Terms of use");
    await page.goto("/account");
    await accountItem(page, "Request account closure");
    await expect(page.getByText(/reopen the account/)).toBeVisible();
    await page.getByLabel("Current password").fill("Incorrect synthetic password");
    await page.getByLabel("Type CLOSE to confirm").fill("CLOSE");
    await page.getByRole("button", { name: "Request closure and sign out" }).click();
    await expect(page.locator("main").getByRole("alert")).toContainText("current password is incorrect");
    expect((await context.request.get("/api/v1/auth/me")).status()).toBe(200);
    await page.getByLabel("Current password").fill(password);
    const shell = await context.request.get("/account/closure");
    expect(shell.headers()["cache-control"]).toContain("no-store");
    expect((await shell.text()).includes(email)).toBe(false);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    await page.getByRole("button", { name: "Request closure and sign out" }).click();
    await expect(page.getByRole("status")).toContainText("Closure requested");
    await expect(page.getByRole("status")).toContainText("not been erased");
    expect((await context.request.get("/api/v1/auth/me")).status()).toBe(401);
    expect((await other.request.get("/api/v1/auth/me")).status()).toBe(401);
    await second.reload();
    await expect(second).toHaveURL(/\/login$/);
    await page.getByRole("link", { name: "Back to sign in" }).click();
    await page.getByLabel("Email address").fill(email);
    await page.getByLabel("Password", { exact: true }).fill(password);
    await page.getByRole("button", { name: "Sign in", exact: true }).click();
    await expect(page.locator("form").getByRole("alert")).toContainText("Email or password is incorrect");
    expect(await page.evaluate(() => localStorage.length + sessionStorage.length)).toBe(0);
    // Changed their mind: reopening within 30 days needs the same email and password.
    await page.getByRole("link", { name: "Reopen account" }).click();
    await page.getByLabel("Email", { exact: true }).fill(email);
    await page.getByLabel("Password", { exact: true }).fill("Incorrect synthetic password");
    await page.getByRole("button", { name: "Reopen my account" }).click();
    await expect(page.locator("main").getByRole("alert")).toContainText("could not reopen");
    await page.getByLabel("Password", { exact: true }).fill(password);
    await page.getByRole("button", { name: "Reopen my account" }).click();
    await expect(page.getByRole("status")).toContainText("open again");
    await signIn(page, email);
    expect((await context.request.get("/api/v1/auth/me")).status()).toBe(200);
  } finally { await other.close(); }
});

test("administrator suspends and reactivates ordinary accounts while revoked sessions stay revoked", async ({ page, context, browser }) => {
  const email = `browser-suspension-${Date.now()}@example.com`;
  await createViaApi(context.request, email, "Synthetic Suspended Resident");
  const tenant = await browser.newContext({ baseURL: "http://127.0.0.1:3000" });
  try {
    const resident = await tenant.newPage();
    await signIn(resident, email);
    await resident.goto("/account/administration");
    await expect(resident.locator("main").getByRole("alert")).toContainText("Administrator permission");
    expect((await tenant.request.get("/api/v1/auth/admin/accounts")).status()).toBe(403);
    const directory = process.env.DWELLGROUND_TEST_MAILBOX;
    if (!directory) throw new Error("Use the isolated browser helper.");
    const invite = JSON.parse(await readFile(path.join(directory, "lifecycle-staff-invite.json"), "utf8")) as { email: string; bootstrap_token: string };
    await page.goto("/staff-setup");
    await page.getByLabel("Staff email").fill(invite.email);
    await page.getByLabel("Password", { exact: true }).fill("Synthetic browser staff passphrase 2026!");
    await page.getByLabel("Activation token", { exact: true }).fill(invite.bootstrap_token);
    await page.getByRole("button", { name: "Start authenticator setup" }).click();
    const key = await page.getByLabel("Authenticator setup key").textContent();
    await page.getByLabel("Authenticator code", { exact: true }).fill(authenticatorCode(key!));
    await page.getByRole("button", { name: "Confirm authenticator" }).click();
    await page.getByRole("link", { name: "I have saved my codes — continue" }).click();
    await accountItem(page, "Account security");
    await page.getByRole("link", { name: "Manage ordinary accounts", exact: true }).click();
    const card = page.getByRole("list", { name: "Ordinary accounts", exact: true }).locator(":scope > li").filter({ has: page.getByText(email, { exact: true }) });
    await expect(card).toContainText("Status: active");
    await card.getByRole("button", { name: "Suspend account", exact: true }).click();
    await expect(card).toContainText("Status: suspended");
    expect((await tenant.request.get("/api/v1/auth/me")).status()).toBe(401);
    await card.getByRole("button", { name: "Reactivate account", exact: true }).click();
    await expect(card).toContainText("Status: active");
    expect((await tenant.request.get("/api/v1/auth/me")).status()).toBe(401);
    await card.getByRole("button", { name: "View status history" }).click();
    await expect(card.getByLabel("Account status history")).toContainText("reactivated");
    await expect(card.getByLabel("Account status history")).toContainText("suspended");
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    const shell = await context.request.get("/account/administration");
    expect(shell.headers()["cache-control"]).toContain("no-store");
    expect((await shell.text()).includes(email)).toBe(false);
    await signIn(resident, email);
    expect((await tenant.request.get("/api/v1/auth/me")).status()).toBe(200);
  } finally { await tenant.close(); }
});

test("landlord onboarding rotates sessions and private drafts support edit, owner isolation and archive", async ({ page, context, browser }) => {
  test.setTimeout(60_000);
  const email = `browser-owner-${Date.now()}@example.com`;
  const label = "2-bedroom flat";
  const address = "99 Fictional Street, Test Unit A";
  await createViaApi(context.request, email, "Synthetic Property Owner");
  await page.goto(await testMailLink(email, "verify_email"));
  await page.getByRole("button", { name: "Confirm email" }).click();
  await expect(page.getByRole("status")).toContainText("Email verified");
  await signIn(page, email);
  const otherDevice = await browser.newContext({ baseURL: "http://127.0.0.1:3000" });
  const otherOwner = await browser.newContext({ baseURL: "http://127.0.0.1:3000" });
  try {
    await signIn(await otherDevice.newPage(), email, true);
    await page.getByRole("link", { name: "List a house for rent", exact: true }).click();
    // Decision 210: signed in is enough; only the honesty pledge is needed.
    await expect(page.getByLabel("Current password")).toHaveCount(0);
    await page.getByRole("checkbox").check();
    await page.getByRole("button", { name: "Turn on listing", exact: true }).click();
    await expect(page).toHaveURL(/\/landlord\/properties$/);
    expect((await otherDevice.request.get("/api/v1/auth/me")).status()).toBe(401);
    const account = await (await context.request.get("/api/v1/auth/me")).json();
    expect(account.roles).toEqual(["landlord", "tenant"]);
    expect(account.phone_verified).toBe(false);
    // Decision 215: one tap opens the one-page form; nothing else is asked first.
    await page.getByRole("button", { name: "Start listing my house", exact: true }).click();
    await expect(page).toHaveURL(/\/list$/);
    await expect(page.getByRole("heading", { name: "List your house", exact: true })).toBeVisible();
    await page.getByRole("group", { name: "Type", exact: true }).getByText("Flat", { exact: true }).click();
    await page.getByRole("group", { name: "Furnishing", exact: true }).getByText("Unfurnished", { exact: true }).click();
    await page.getByLabel("Bedrooms", { exact: true }).fill("2");
    await page.getByLabel("Bathrooms", { exact: true }).fill("1");
    await page.getByLabel("Street name or nearby landmark", { exact: true }).fill("Synthetic quiet street");
    await page.getByLabel("About the house (optional)", { exact: true }).fill("Synthetic flat");
    await page.getByLabel("Exact address (private)", { exact: true }).fill(address);
    await page.getByRole("button", { name: "Save and finish later", exact: true }).click();
    await expect(page.getByRole("status").filter({ hasText: "Saved. Come back any time" })).toBeVisible();
    await expect(page.getByRole("heading", { name: /The house\s*Done/ })).toBeVisible();
    const list = await (await context.request.get("/api/v1/landlord/properties")).json();
    const propertyId = list.items[0].id as string;
    expect(list.items[0].version).toBe(2);
    expect(JSON.stringify(list)).not.toContain(address);
    const shell = await context.request.get("/landlord/properties");
    expect(shell.headers()["cache-control"]).toContain("no-store");
    expect(shell.headers()["referrer-policy"]).toBe("no-referrer");
    expect(await shell.text()).not.toContain(address);
    await page.goto("/landlord/properties");
    await expect(page.getByRole("list", { name: "My houses", exact: true })).toContainText(label);
    await expect(page.getByRole("button", { name: "Add another house", exact: true })).toBeVisible();
    // Decision 217: each house says whether renters can see it.
    await expect(page.getByRole("list", { name: "My houses", exact: true })).toContainText("Not listed yet");
    await expect(page.getByRole("link", { name: "Finish listing", exact: true })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    expect(await page.evaluate(() => localStorage.length + sessionStorage.length)).toBe(0);

    const secondEmail = `browser-owner-other-${Date.now()}@example.com`;
    await createViaApi(otherOwner.request, secondEmail, "Synthetic Other Owner");
    const second = await otherOwner.newPage();
    await second.goto(await testMailLink(secondEmail, "verify_email"));
    await second.getByRole("button", { name: "Confirm email" }).click();
    await expect(second.getByRole("status")).toContainText("Email verified");
    await signIn(second, secondEmail);
    const token = (await (await otherOwner.request.get("/api/v1/auth/csrf")).json()).csrf_token;
    const enrollment = await otherOwner.request.post("/api/v1/auth/landlord-enrollment", { data: { password, acknowledgement: true }, headers: { Origin: "http://127.0.0.1:3000", "X-CSRF-Token": token } });
    expect(enrollment.status()).toBe(200);
    expect((await otherOwner.request.get(`/api/v1/landlord/properties/${propertyId}`)).status()).toBe(404);
    expect((await (await otherOwner.request.get("/api/v1/landlord/properties")).json()).items).toEqual([]);

    await page.getByRole("button", { name: "Remove this house", exact: true }).click();
    await expect(page.getByRole("list", { name: "My houses", exact: true })).toContainText("Removed");
    await expect(page.getByRole("link", { name: "Finish listing", exact: true })).toHaveCount(0);
    const detail = await (await context.request.get(`/api/v1/landlord/properties/${propertyId}`)).json();
    expect(detail.state).toBe("archived");
    expect(detail.bedrooms).toBe(2);
    expect(detail.bathrooms).toBe(1);
    expect((await context.request.get("/api/v1/rentals")).status()).toBe(404);
  } finally { await otherDevice.close(); await otherOwner.close(); }
});

test("one-page listing form: tap an open area, fill rent and amenities, then see what is left (decision 215)", async ({ page, context }) => {
  test.setTimeout(60_000);
  await page.setViewportSize({ width: 375, height: 667 });
  // The test servers have no open areas, so the area list and the area save are stood in for.
  const gwarinpa = { id: "aaaaaaaa-1111-4222-8333-444444444444", label: "Gwarinpa" };
  const dawaki = { id: "bbbbbbbb-1111-4222-8333-444444444444", label: "Dawaki" };
  const areaSaves: Record<string, unknown>[] = [];
  await page.route("**/api/v1/areas", (route) => route.fulfill({ json: { items: [dawaki, gwarinpa] } }));
  await page.route("**/api/v1/landlord/properties/*/location", async (route) => {
    if (route.request().method() !== "POST") return route.continue();
    const body = route.request().postDataJSON();
    areaSaves.push(body);
    await route.fulfill({ json: { property_id: "x", node_id: gwarinpa.id, path: [gwarinpa], version: 1, property_version: body.expected_property_version, updated_at: null, can_update: true, pilot_approved: false } });
  });
  const email = `browser-form-${Date.now()}@example.com`;
  await createViaApi(context.request, email, "Synthetic Form Owner");
  await page.goto(await testMailLink(email, "verify_email"));
  await page.getByRole("button", { name: "Confirm email" }).click();
  await expect(page.getByRole("status")).toContainText("Email verified");
  await signIn(page, email);
  await page.goto("/account/landlord");
  await page.getByRole("checkbox").check();
  await page.getByRole("button", { name: "Turn on listing", exact: true }).click();
  await page.getByRole("button", { name: "Start listing my house", exact: true }).click();
  await expect(page).toHaveURL(/\/list$/);
  const propertyId = new URL(page.url()).pathname.split("/").at(-2)!;
  // Decision 240: progress at the top, with a jump to the next unfinished part.
  const progress = page.getByRole("region", { name: "Your progress" });
  await expect(progress).toContainText("0 of 5 parts done");
  await expect(progress.getByRole("link", { name: "The house", exact: true })).toHaveAttribute("href", "#house");

  await page.getByRole("group", { name: "Type", exact: true }).getByText("Flat", { exact: true }).click();
  await page.getByLabel("Bedrooms", { exact: true }).fill("2");
  await page.getByLabel("Bathrooms", { exact: true }).fill("2");
  await page.getByRole("group", { name: "Furnishing", exact: true }).getByText("Semi-furnished", { exact: true }).click();
  // Decision 244: "About the house" is optional, so it is left empty here.
  // Decision 219: the descriptions are public, so a phone number in them turns the box red.
  const street = page.getByLabel("Street name or nearby landmark", { exact: true });
  await street.fill("Call 0803 123 4567");
  await street.blur();
  await expect(street).toHaveAttribute("aria-invalid", "true");
  await expect(street).toHaveAccessibleDescription(/Remove phone numbers, emails and links/);
  await street.fill("Synthetic quiet street");
  await expect(street).not.toHaveAttribute("aria-invalid", "true");
  await page.getByLabel("Exact address (private)", { exact: true }).fill("12 Fictional Close");

  const areas = page.getByRole("group", { name: "Tap the area the house is in", exact: true });
  await expect(areas.getByText("Dawaki", { exact: true })).toBeVisible();
  await areas.getByText("Gwarinpa", { exact: true }).click();
  await expect(page.getByRole("radio", { name: "Gwarinpa", exact: true })).toBeChecked();
  expect(areaSaves).toEqual([{ node_id: gwarinpa.id, expected_version: 0, expected_property_version: 1 }]);
  // Decision 216: every action that saves shows a short pop-up.
  await expect(page.getByRole("status").filter({ hasText: "Area saved: Gwarinpa." })).toBeVisible();

  await page.getByLabel("Rent (₦)", { exact: true }).fill("1,500,000");
  await page.getByLabel("Caution deposit (₦)", { exact: true }).fill("200000");
  await expect(page.getByLabel("When is it returned?", { exact: true })).toHaveValue(/Returned when the tenant moves out/);
  for (const name of ["Service charge (₦)", "Agreement fee (₦)", "Estate charge (₦)"]) await page.getByLabel(name, { exact: true }).fill("0");
  // Decision 216: a required box left empty turns red once the owner leaves it.
  const utility = page.getByLabel("Utility deposit (₦)", { exact: true });
  await utility.focus();
  await utility.blur();
  await expect(utility).toHaveAttribute("aria-invalid", "true");
  await expect(utility).toHaveAccessibleDescription("Type 0 if there is none.");
  await expect(page.getByLabel("Caution deposit (₦)", { exact: true })).not.toHaveAttribute("aria-invalid", "true");
  await expect(page.getByRole("radio", { name: "No", exact: true }).first()).toBeChecked();
  for (const name of ["Water supply", "Electricity connection", "Parking space", "Fenced compound", "Security guard", "Internet connection"]) {
    await page.getByRole("group", { name, exact: true }).getByText("Yes", { exact: true }).click();
  }
  for (const name of ["Renters may see my phone number", "Renters may reach me on WhatsApp", "Share the exact address once a viewing is agreed"]) {
    await page.getByRole("group", { name, exact: true }).getByText("No", { exact: true }).click();
  }
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.getByRole("button", { name: "List my house", exact: true }).click();
  await expect(page.getByRole("status").filter({ hasText: "Almost there. Fill in the parts marked in red." })).toBeVisible();
  await expect(utility).toBeFocused();
  await expect(page.getByRole("alert").filter({ hasText: "Almost there" })).toContainText("Rent and move-in costs");
  await expect(page.getByText("Add at least one photo.", { exact: true })).toBeVisible();
  await utility.fill("0");
  await expect(utility).not.toHaveAttribute("aria-invalid", "true");
  await expect(page.getByRole("alert").filter({ hasText: "Almost there" })).not.toContainText("Rent and move-in costs");
  // SRS-A-004 (decision 223): the optional street part saves with the same button.
  const streetPart = page.getByRole("region", { name: "Your street (optional)" });
  await streetPart.getByRole("group", { name: "Road to the house" }).getByText("Tarred and good", { exact: true }).click();
  await streetPart.getByRole("group", { name: "Where the house gets water" }).getByText("Borehole", { exact: true }).click();
  await page.getByRole("button", { name: "List my house", exact: true }).click();

  // The real backend decides: only the photo (and the stood-in area) are left.
  const left = page.getByRole("alert").filter({ hasText: "Almost there" });
  await expect(left).toContainText("At least one photo");
  for (const done of ["House details", "Rent and move-in costs", "Amenities", "Still available"]) await expect(left).not.toContainText(done);
  for (const section of ["The house", "Rent and charges", "What the house has"]) {
    await expect(page.getByRole("heading", { name: new RegExp(`${section}\\s*Done`) })).toBeVisible();
  }
  await expect(page.getByRole("dialog", { name: "Before you list" })).toBeHidden();
  const offer = (await (await context.request.get(`/api/v1/landlord/properties/${propertyId}/rental-offer`)).json()).offer;
  expect(offer.costs.complete).toBe(true);
  expect(offer.costs.total_mandatory_move_in_kobo).toBe(170_000_000);
  expect(offer.costs.agency_charge_kobo).toBe(0);
  const house = await (await context.request.get(`/api/v1/landlord/properties/${propertyId}`)).json();
  expect(house.label).toBe("2-bedroom flat, Gwarinpa");
  const availability = await (await context.request.get(`/api/v1/landlord/properties/${propertyId}/availability`)).json();
  expect(availability.fresh).toBe(true);
  const streetSaved = await (await context.request.get(`/api/v1/landlord/properties/${propertyId}/street`)).json();
  expect([streetSaved.road, streetSaved.water_source, streetSaved.power, streetSaved.version]).toEqual(["tarred_good", "borehole", "unknown", 1]);
  // Decision 217: a live house shows as live in "My houses" with an Edit button (status stood in).
  await page.route(`**/api/v1/landlord/properties/${propertyId}/listing`, (route) => route.fulfill({ json: { state: "listed", published: true, reasons: [] } }));
  // Decision 220: messages and viewing requests for each house, and one red number on Account (stood in).
  const asked = (unread: number) => ({ id: crypto.randomUUID(), property_id: propertyId, listing_label: null, counterpart: "Ada", role: "owner", state: "open", version: 1, message_count: 2, unread, updated_at: "2026-12-09T10:00:00Z" });
  await page.route("**/api/v1/auth/enquiries", (route) => route.fulfill({ json: { items: [asked(1), asked(0)], unread: 1 } }));
  await page.route("**/api/v1/auth/viewings", (route) => route.fulfill({ json: { items: [{ id: crypto.randomUUID(), property_id: propertyId, listing_label: null, counterpart: "Ada", role: "owner", state: "requested", starts_at: "2026-12-12T10:00:00Z", proposed_by: "tenant", version: 1, actions: ["confirm"], needs_response: true, updated_at: "2026-12-09T10:00:00Z" }], needs_response: 1 } }));
  await page.goto("/landlord/properties");
  const myHouses = page.getByRole("list", { name: "My houses", exact: true });
  await expect(myHouses.getByRole("link", { name: "2 messages (1 new)", exact: true })).toHaveAttribute("href", "/account/enquiries");
  await expect(myHouses.getByRole("link", { name: "1 viewing", exact: true })).toHaveAttribute("href", "/account/viewings");
  await expect(myHouses).toContainText("To do: Reply to 1 new message · Answer 1 viewing request");
  const menu = page.getByRole("navigation", { name: "Main", exact: true });
  await expect(menu.getByTestId("nav-waiting-count")).toHaveText("2");
  await expect(menu.getByRole("link", { name: "Account", exact: true })).toHaveAccessibleDescription("2 new messages or viewing requests");
  await expect(page.getByRole("list", { name: "My houses", exact: true })).toContainText("Live: renters can see it");
  await expect(page.getByRole("link", { name: "Edit", exact: true })).toHaveAttribute("href", `/landlord/properties/${propertyId}/list`);
  await expect(page.getByRole("link", { name: "See it as renters do", exact: true })).toHaveAttribute("href", `/listings/${propertyId}`);
  expect(await page.evaluate(() => localStorage.length + sessionStorage.length)).toBe(0);
});

test("rental cards lead with the price, show rooms, services and two labels, and offer a save heart (decision 218)", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 667 });
  // The test servers have no published houses, so two are stood in for.
  const base = { neighbourhood: "Gwarinpa", furnishing: "furnished", rent_period: "year", annual_equivalent_rent_kobo: null, availability_confirmed_on: "2026-12-01", checks: [] };
  const first = { ...base, id: "aaaaaaaa-2222-4333-8444-555555555555", property_type: "self_contained", bedrooms: 1, bathrooms: 1, rent_amount_kobo: 150_000_000, total_mandatory_move_in_kobo: 170_000_000, available_from: "2026-01-01", photo_id: "bbbbbbbb-2222-4333-8444-555555555555", photo_count: 3, water_supply: "present", electricity_connection: "absent" };
  const second = { ...base, id: "cccccccc-2222-4333-8444-555555555555", neighbourhood: "Dawaki", property_type: "flat", bedrooms: 3, bathrooms: 2, rent_amount_kobo: 350_000_000, total_mandatory_move_in_kobo: 350_000_000, available_from: "2099-01-15", photo_id: null, photo_count: 0, water_supply: "unknown", electricity_connection: "present" };
  await page.route("**/api/v1/listings?**", (route) => route.fulfill({ json: { items: [first, second], page: 1, has_more: false, complete: true, area_supported: true } }));
  await page.route("**/api/v1/listings", (route) => route.fulfill({ json: { items: [first, second], page: 1, has_more: false, complete: true, area_supported: true } }));
  await page.route("**/api/v1/listings/*/photos/*", (route) => route.fulfill({ contentType: "image/png", body: Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=", "base64") }));
  await page.goto("/listings");
  const cards = page.getByRole("listitem").filter({ has: page.locator('a[href^="/listings/"]') });
  await expect(cards).toHaveCount(2);
  const one = cards.nth(0);
  await expect(one).toContainText("₦1,500,000 a year");
  await expect(one).not.toContainText(".00");
  await expect(one).toContainText("Self-contained · 1 bed · 1 bath · Gwarinpa");
  await expect(one).toContainText("₦1,700,000 total to move in");
  await expect(one).toContainText("Water");
  await expect(one).toContainText("No electricity");
  await expect(one).toContainText("3 photos");
  await expect(one).toContainText("Available now");
  await expect(one).toContainText("Not checked yet");
  await expect(one.getByRole("link", { name: "Sign in to save this house", exact: true })).toHaveAttribute("href", "/login");
  const two = cards.nth(1);
  await expect(two).toContainText("Flat · 3 bed · 2 bath · Dawaki");
  await expect(two).not.toContainText("total to move in");
  await expect(two).not.toContainText("Water");
  await expect(two).toContainText("Electricity");
  await expect(two).toContainText("From 15 Jan");
  await expect(two).toContainText("No photo yet");
  await expect(page.getByText("2 houses", { exact: true })).toBeVisible();
  // The first price shows on the first phone screen.
  const price = await one.getByText("₦1,500,000 a year").boundingBox();
  expect(price!.y + price!.height).toBeLessThan(667 - 56);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

test("the Areas page leads with each area's houses and what owners say, with one line for unchecked notes (decision 222)", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 667 });
  // The test servers have no open areas or published houses, so both are stood in for.
  const unchecked = ["road_access", "transport", "commuting", "amenities", "water", "electricity", "drainage"].map(category => ({ category, status: "not_assessed", observation_count: 0, source_types: [] }));
  const gwarinpa = { id: "aaaaaaaa-3333-4444-8555-666666666666", label: "Gwarinpa", coverage: unchecked };
  const dawaki = { id: "bbbbbbbb-3333-4444-8555-666666666666", label: "Dawaki", coverage: [{ category: "road_access", status: "present", observation_count: 2, source_types: ["reporter"] }, ...unchecked.slice(1)] };
  await page.route("**/api/v1/areas", (route) => route.fulfill({ json: { items: [gwarinpa, dawaki] } }));
  await page.route("**/api/v1/listings/areas", (route) => route.fulfill({ json: { items: [
    { area_id: gwarinpa.id, houses: 3, lowest_annual_rent_kobo: 80_000_000, water_present: 3, electricity_present: 2 },
    { area_id: dawaki.id, houses: 0, lowest_annual_rent_kobo: null, water_present: 0, electricity_present: 0 },
  ] } }));
  await page.goto("/areas");
  const g = page.getByRole("region", { name: "Gwarinpa" });
  await expect(g).toContainText("3 houses for rent · from ₦800,000 a year");
  await expect(g).toContainText("Water supply: 3 of 3 houses");
  await expect(g).toContainText("Electricity: 2 of 3 houses");
  await expect(g.getByRole("link", { name: "See the 3 houses in Gwarinpa", exact: true })).toHaveAttribute("href", `/listings?area=${gwarinpa.id}`);
  await expect(g).toContainText("Checked area notes: coming soon.");
  await expect(page.getByText("DWELLGROUND has not checked what owners say.", { exact: false })).toBeVisible();
  const d = page.getByRole("region", { name: "Dawaki" });
  await expect(d).toContainText("No houses for rent here yet.");
  await expect(d.getByRole("link", { name: "Own a house here? List it free", exact: true })).toHaveAttribute("href", "/register?for=landlord");
  await expect(d.getByRole("link", { name: "Read 2 checked area notes", exact: true })).toHaveAttribute("href", `/areas/${dawaki.id}`);
  await expect(page.locator("main")).not.toContainText("Not assessed");
  // The first area's houses button shows on the first phone screen.
  const button = await g.getByRole("link", { name: "See the 3 houses in Gwarinpa", exact: true }).boundingBox();
  expect(button!.y + button!.height).toBeLessThan(667 - 56);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await g.getByRole("link", { name: "See the 3 houses in Gwarinpa", exact: true }).click();
  await expect(page).toHaveURL(new RegExp(`/listings\\?area=${gwarinpa.id}$`));
});

test("the house page shows photos, a plain cost breakdown, facts, the owner's words and a contact bar (decision 219)", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 667 });
  // The test servers have no published houses, so one is stood in for (the server read finds none).
  const id = "dddddddd-2222-4333-8444-555555555555";
  const photos = ["eeeeeeee-2222-4333-8444-000000000001", "eeeeeeee-2222-4333-8444-000000000002", "eeeeeeee-2222-4333-8444-000000000003"];
  const listing = {
    id, neighbourhood: "Gwarinpa", property_type: "self_contained", bedrooms: 1, bathrooms: 1, furnishing: "furnished",
    water_supply: "present", electricity_connection: "absent", parking: "present", fenced_compound: "present", security_presence: "absent", internet_connection: "unknown",
    rent_amount_kobo: 150_000_000, rent_period: "year", upfront_periods: 1, available_from: "2026-01-01",
    charges: [
      { category: "caution_deposit", amount_kobo: 20_000_000, currency: "NGN", mandatory: true, refundability: "refundable", frequency: "once", due_before_move_in_kobo: 20_000_000 },
      { category: "service", amount_kobo: 0, currency: "NGN", mandatory: true, refundability: "non_refundable", frequency: "once", due_before_move_in_kobo: 0 },
    ],
    costs: { annual_equivalent_rent_kobo: 150_000_000, required_upfront_rent_kobo: 150_000_000, mandatory_non_rent_upfront_kobo: 0, required_refundable_deposits_kobo: 20_000_000, optional_upfront_kobo: 0, total_mandatory_move_in_kobo: 170_000_000, complete: true },
    photo_ids: photos, checks: [], availability_confirmed_on: "2026-12-01", contact_options: [], viewing_address_shared: true,
    description: "Newly painted with tiled floors.\nPrepaid meter.", area_description: "Quiet street near the market",
  };
  await page.route(`**/api/v1/listings/${id}`, (route) => route.fulfill({ json: listing }));
  await page.route(`**/api/v1/listings/${id}/photos/*`, (route) => route.fulfill({ contentType: "image/png", body: Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=", "base64") }));
  await page.goto(`/listings/${id}`);
  await expect(page.getByRole("heading", { name: "Self-contained in Gwarinpa", exact: true })).toBeVisible();
  const gallery = page.getByRole("region", { name: "Photos of the house, 3 in all" });
  await expect(gallery).toBeVisible();
  await expect(page.getByText("1 of 3", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Next photo", exact: true }).click();
  await expect(page.getByText("2 of 3", { exact: true })).toBeVisible();
  await expect(page.getByRole("link", { name: "Sign in to save this house", exact: true })).toBeVisible();
  const costs = page.getByRole("region", { name: "What you pay to move in" });
  await expect(costs).toContainText("Rent for 1 year");
  await expect(costs).toContainText("Caution deposit (refundable)");
  await expect(costs).toContainText("₦200,000");
  await expect(costs).not.toContainText("Service charge");
  await expect(costs).toContainText("Total to move in₦1,700,000");
  await expect(costs).toContainText("No agency fee.");
  const facts = page.getByRole("region", { name: "What the house has" });
  for (const fact of ["1 bedroom", "1 bathroom", "Furnished", "Water", "No electricity", "Parking", "Fenced", "No security guard", "Internet: not stated"]) await expect(facts).toContainText(fact);
  const owner = page.getByRole("region", { name: "From the owner" });
  await expect(owner).toContainText("Newly painted with tiled floors.");
  await expect(owner).toContainText("Quiet street near the market");
  await expect(page.getByText("Available now", { exact: true })).toBeVisible();
  // Decision 226: one tap shares the house on WhatsApp with only its public facts.
  const share = page.getByRole("link", { name: "Share on WhatsApp", exact: true });
  await expect(share).toHaveAttribute("target", "_blank");
  const shared = new URL((await share.getAttribute("href"))!);
  expect(shared.origin + shared.pathname).toBe("https://wa.me/");
  expect(shared.searchParams.get("text")).toBe(`Self-contained in Gwarinpa, ₦1,500,000 a year, on DWELLGROUND: https://dwellground.com/listings/${id}`);
  // The contact bar stays above the bottom menu and leads to the contact section.
  const bar = page.getByRole("button", { name: "Contact owner", exact: true });
  await expect(bar).toBeInViewport();
  await bar.click();
  await expect(page.getByRole("heading", { name: "Contact the owner or arrange a viewing" })).toBeInViewport();
  // Decision 239: the bar steps aside so it never covers the contact box.
  await expect(bar).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

function contactListing(id: string) {
  return {
    id, neighbourhood: "Dawaki", property_type: "house", bedrooms: 3, bathrooms: 2, furnishing: "unfurnished",
    water_supply: "present", electricity_connection: "present", parking: "present", fenced_compound: "absent", security_presence: "present", internet_connection: "absent",
    rent_amount_kobo: 400_000_000, rent_period: "year", upfront_periods: 1, available_from: "2026-01-01", charges: [],
    costs: { annual_equivalent_rent_kobo: 400_000_000, required_upfront_rent_kobo: 400_000_000, mandatory_non_rent_upfront_kobo: 0, required_refundable_deposits_kobo: 0, optional_upfront_kobo: 0, total_mandatory_move_in_kobo: 400_000_000, complete: true },
    photo_ids: [], checks: [], availability_confirmed_on: "2026-12-01", contact_options: ["phone", "whatsapp"], viewing_address_shared: false,
  };
}

test("a shown owner number opens a call or WhatsApp in one tap (decision 226)", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 667 });
  // Stood in for: a published house sharing both numbers and a signed-in renter.
  const id = "dddddddd-4444-4555-8666-777777777777";
  const listing = contactListing(id);
  await page.route(`**/api/v1/listings/${id}`, (route) => route.fulfill({ json: listing }));
  await page.route("**/api/v1/auth/me", (route) => route.fulfill({ json: { id: "aaaaaaaa-4444-4555-8666-777777777777", full_name: "Synthetic Renter", email: "renter@example.com", roles: ["tenant"], email_verified: true, phone_verified: true } }));
  await page.route("**/api/v1/auth/csrf", (route) => route.fulfill({ json: { csrf_token: "synthetic-token" } }));
  await page.route(`**/api/v1/listings/${id}/contact`, (route) => route.fulfill({ json: { channel: route.request().postDataJSON().channel, phone: "+2348031234567" } }));
  await page.goto(`/listings/${id}`);
  const contact = page.getByRole("region", { name: "Contact the owner or arrange a viewing" });
  await contact.getByRole("button", { name: "Show phone number", exact: true }).click();
  await expect(contact.getByRole("link", { name: "Call the owner", exact: true })).toHaveAttribute("href", "tel:+2348031234567");
  await contact.getByRole("button", { name: "Show WhatsApp number", exact: true }).click();
  const chat = contact.getByRole("link", { name: "Open in WhatsApp", exact: true });
  const opened = new URL((await chat.getAttribute("href"))!);
  expect(opened.origin + opened.pathname).toBe("https://wa.me/2348031234567");
  expect(opened.searchParams.get("text")).toBe(`Hello, I saw your house on DWELLGROUND and I am interested: ${page.url()}`);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

test("a renter without a confirmed phone can ask a question; the number and viewings wait for the phone (SRS-A-005)", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 667 });
  // Stood in for: a published house sharing both numbers and a renter with only a confirmed email.
  const id = "dddddddd-5555-4666-8777-888888888888";
  await page.route(`**/api/v1/listings/${id}`, (route) => route.fulfill({ json: contactListing(id) }));
  await page.route("**/api/v1/auth/me", (route) => route.fulfill({ json: { id: "aaaaaaaa-7777-4888-8999-aaaaaaaaaaaa", full_name: "Synthetic Renter", email: "renter@example.com", roles: ["tenant"], email_verified: true, phone_verified: false } }));
  await page.route("**/api/v1/auth/phone-verification", (route) => route.fulfill({ json: { verified_phone: null, pending_phone: null, expires_at: null, attempts_remaining: 0, sms_available: true, resend_in_seconds: 0 } }));
  await page.goto(`/listings/${id}`);
  const contact = page.getByRole("region", { name: "Contact the owner or arrange a viewing" });
  await expect(contact.getByLabel("Ask a question")).toBeVisible();
  // Decision 242: one tap adds a common question.
  await contact.getByRole("button", { name: "Is it still available?" }).click();
  await contact.getByRole("button", { name: "Can I see it this week?" }).click();
  await expect(contact.getByLabel("Ask a question")).toHaveValue("Is it still available? Can I see it this week?");
  // Decision 239: plain words for what the house does not have.
  await expect(page.getByRole("region", { name: "What the house has" })).toContainText("Not fenced");
  await expect(contact.getByRole("button", { name: "Show phone number", exact: true })).toHaveCount(0);
  await expect(contact.getByRole("button", { name: "Request viewing", exact: true })).toHaveCount(0);
  await expect(contact.getByRole("link", { name: "Confirm my phone", exact: true })).toHaveAttribute("href", `/verify-phone?next=${encodeURIComponent(`/listings/${id}#contact`)}`);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

test("rent and bedroom buttons narrow the rentals in one tap, with a shareable address (decision 242)", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 667 });
  // Stood in for: no open areas and an empty result.
  await page.route("**/api/v1/areas", (route) => route.fulfill({ json: { items: [] } }));
  await page.route("**/api/v1/listings?**", (route) => route.fulfill({ json: { items: [], page: 1, has_more: false, complete: true, area_supported: true } }));
  await page.goto("/listings");
  const rent = page.getByRole("navigation", { name: "Yearly rent" });
  await expect(rent.getByRole("link", { name: "Any price" })).toHaveAttribute("aria-current", "page");
  await rent.getByRole("link", { name: "Up to ₦1m" }).click();
  await expect(page).toHaveURL(/max_annual_rent=1000000/);
  await expect(rent.getByRole("link", { name: "Up to ₦1m" })).toHaveAttribute("aria-current", "page");
  await page.getByRole("navigation", { name: "Bedrooms" }).getByRole("link", { name: "2+ bed" }).click();
  await expect(page).toHaveURL(/max_annual_rent=1000000/);
  await expect(page).toHaveURL(/min_bedrooms=2/);
  await expect(page.locator("details")).not.toHaveAttribute("open", "");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

test("a signed-in renter asks for an email about new houses like their search and can remove it (decision 228)", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 667 });
  // Stood in for: an open area, a signed-in renter and the alert endpoints.
  const gwarinpa = { id: "aaaaaaaa-5555-4666-8777-888888888888", label: "Gwarinpa", coverage: [] };
  const empty = { items: [], page: 1, has_more: false, complete: true, area_supported: true };
  await page.route("**/api/v1/areas", (route) => route.fulfill({ json: { items: [gwarinpa] } }));
  await page.route("**/api/v1/listings?**", (route) => route.fulfill({ json: empty }));
  await page.route("**/api/v1/auth/me", (route) => route.fulfill({ json: { id: "aaaaaaaa-6666-4777-8888-999999999999", full_name: "Synthetic Renter", email: "renter@example.com", roles: ["tenant"], email_verified: true, phone_verified: true } }));
  await page.route("**/api/v1/listings/saved", (route) => route.fulfill({ json: { items: [] } }));
  await page.route("**/api/v1/auth/csrf", (route) => route.fulfill({ json: { csrf_token: "synthetic-token" } }));
  const alert = { id: "bbbbbbbb-6666-4777-8888-999999999999", area_id: gwarinpa.id, area: "Gwarinpa", property_type: "flat", max_annual_rent_kobo: 200_000_000, created_at: "2026-12-22T10:00:00Z", expires_at: "2027-03-22T10:00:00Z" };
  let sent: unknown = null;
  await page.route("**/api/v1/auth/house-alerts", (route) => {
    if (route.request().method() === "POST") { sent = route.request().postDataJSON(); return route.fulfill({ json: { items: [alert], limit: 3 } }); }
    return route.fulfill({ json: { items: [], limit: 3 } });
  });
  await page.route(`**/api/v1/auth/house-alerts/${alert.id}/remove`, (route) => route.fulfill({ json: { items: [], limit: 3 } }));
  await page.goto(`/listings?area=${gwarinpa.id}&property_type=flat&max_annual_rent=2000000`);
  const box = page.getByRole("region", { name: "Get an email when a new house is listed" });
  await expect(box).toContainText("For this search: Flat in Gwarinpa, up to ₦2,000,000 a year.");
  await box.getByRole("button", { name: "Email me", exact: true }).click();
  await expect(box.getByRole("status")).toHaveText("Alert saved. We will email you when a matching house is listed.");
  expect(sent).toEqual({ area_id: gwarinpa.id, property_type: "flat", max_annual_rent: 2000000 });
  await expect(box.getByRole("listitem")).toContainText("Flat in Gwarinpa, up to ₦2,000,000 a year");
  await box.getByRole("button", { name: "Remove", exact: true }).click();
  await expect(box.getByRole("status")).toHaveText("Alert removed.");
  await expect(box.getByRole("listitem")).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  expect(await page.evaluate(() => localStorage.length + sessionStorage.length)).toBe(0);
});

test("an open conversation shows new messages by itself and sends without reloading, like a chat app (decision 231)", async ({ page }) => {
  test.setTimeout(60_000);
  await page.setViewportSize({ width: 375, height: 667 });
  // Stood in for: a renter's open conversation; the owner answers while the page is open.
  const id = "eeeeeeee-5555-4666-8777-888888888888";
  const base = { id, property_id: "ffffffff-5555-4666-8777-888888888888", listing_label: null, counterpart: "Ada", role: "tenant", state: "open" };
  const asked = { sequence: 1, author: "tenant", body: "Is the flat still free?", created_at: "2026-12-22T10:00:00Z" };
  const answered = { sequence: 2, author: "owner", body: "Yes, it is free.", created_at: "2026-12-22T10:01:00Z" };
  const sent = { sequence: 3, author: "tenant", body: "Can I see it on Friday?", created_at: "2026-12-22T10:02:00Z" };
  let detail = { ...base, version: 1, message_count: 1, unread: 0, updated_at: asked.created_at, messages: [asked] };
  let reads = 0;
  await page.route(`**/api/v1/auth/enquiries/${id}`, (route) => { reads += 1; return route.fulfill({ json: detail }); });
  await page.route("**/api/v1/auth/csrf", (route) => route.fulfill({ json: { csrf_token: "synthetic-token" } }));
  await page.route(`**/api/v1/auth/enquiries/${id}/read`, (route) => route.fulfill({ json: { ...detail, unread: 0 } }));
  let body: unknown = null;
  await page.route(`**/api/v1/auth/enquiries/${id}/messages`, (route) => {
    body = route.request().postDataJSON();
    detail = { ...base, version: 3, message_count: 3, unread: 0, updated_at: sent.created_at, messages: [asked, answered, sent] };
    return route.fulfill({ json: detail });
  });
  await page.route(`**/api/v1/auth/outcomes/enquiry/${id}`, (route) => route.fulfill({ json: { id: null, property_id: base.property_id, role: "tenant", label: "not_reported", i_reported: false, locked: false, version: 0 } }));
  await page.goto(`/account/enquiries/${id}`);
  const messages = page.getByRole("list", { name: "Messages" });
  await expect(messages.getByRole("listitem")).toHaveCount(1);
  // Decision 240: "Did you agree a rental?" waits until the owner has replied.
  const rental = page.getByRole("heading", { name: "Did you agree a rental?" });
  await expect(rental).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Check for new messages" })).toHaveCount(0);
  // The owner answers; it appears without any tap.
  detail = { ...base, version: 2, message_count: 2, unread: 1, updated_at: answered.created_at, messages: [asked, answered] };
  await expect(messages.getByRole("listitem")).toHaveCount(2, { timeout: 12_000 });
  await expect(messages.getByRole("listitem").nth(1)).toContainText("Ada:");
  await expect(messages.getByRole("listitem").nth(1)).toContainText("Yes, it is free.");
  await expect(page.getByRole("status").filter({ hasText: "New message from Ada." })).toHaveCount(1);
  await expect(rental).toBeVisible();
  // Own messages sit on the right, the other person's on the left.
  const mine = await messages.getByRole("listitem").nth(0).boundingBox();
  const theirs = await messages.getByRole("listitem").nth(1).boundingBox();
  expect(mine!.x).toBeGreaterThan(theirs!.x);
  // The message box stays in view above the bottom menu, and sending clears it.
  const box = page.getByRole("textbox", { name: "Your message" });
  await expect(box).toBeInViewport();
  await box.fill(sent.body);
  await page.getByRole("button", { name: "Send", exact: true }).click();
  await expect(messages.getByRole("listitem")).toHaveCount(3);
  await expect(box).toHaveValue("");
  expect(body).toMatchObject({ expected_message_count: 2, body: sent.body });
  expect(reads).toBeGreaterThan(1);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  expect(await page.evaluate(() => localStorage.length + sessionStorage.length)).toBe(0);
});

test("a new message shows a bar on every page that opens the conversation in one tap (decision 232)", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 667 });
  // Stood in for: an owner with one unread message from Ada.
  const id = "abababab-5555-4666-8777-888888888888";
  const item = { id, property_id: "cdcdcdcd-5555-4666-8777-888888888888", listing_label: "Flat in Dawaki", counterpart: "Ada", role: "owner", state: "open", version: 2, message_count: 2, unread: 1, updated_at: "2026-12-22T10:00:00Z" };
  let list = { items: [item], unread: 1 };
  await page.route("**/api/v1/auth/enquiries", (route) => route.fulfill({ json: list }));
  await page.route("**/api/v1/auth/viewings", (route) => route.fulfill({ json: { items: [], needs_response: 0 } }));
  await page.goto("/areas");
  const menu = page.getByRole("navigation", { name: "Main", exact: true });
  const bar = menu.getByRole("status").filter({ hasText: "New message from Ada" });
  await expect(bar).toBeVisible();
  await expect(bar.getByRole("link", { name: "Open", exact: true })).toHaveAttribute("href", `/account/enquiries/${id}`);
  // "Later" hides it until a newer message arrives.
  await bar.getByRole("button", { name: "Later", exact: true }).click();
  await expect(menu.getByRole("status")).toHaveCount(0);
  list = { items: [{ ...item, message_count: 3, unread: 2, updated_at: "2026-12-22T10:05:00Z" }], unread: 2 };
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(menu.getByRole("status").filter({ hasText: "New message from Ada" })).toBeVisible();
  // Two conversations with new messages lead to the list.
  list = { items: [{ ...item, updated_at: "2026-12-22T10:06:00Z" }, { ...item, id: "efefefef-5555-4666-8777-888888888888", counterpart: "Bayo" }], unread: 2 };
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  const many = menu.getByRole("status").filter({ hasText: "You have 2 new messages" });
  await expect(many.getByRole("link", { name: "Open", exact: true })).toHaveAttribute("href", "/account/enquiries");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  expect(await page.evaluate(() => localStorage.length + sessionStorage.length)).toBe(0);
});

test("the house page shows the owner's street answers, and a renter who viewed can say if they were right (SRS-A-004, decision 223)", async ({ page, context }) => {
  test.setTimeout(60_000);
  await page.setViewportSize({ width: 375, height: 667 });
  // The test servers have no published houses or attended viewings, so both are stood in for.
  const id = "dddddddd-3333-4444-8555-666666666666";
  const listing = {
    id, neighbourhood: "Dawaki", property_type: "flat", bedrooms: 2, bathrooms: 1, furnishing: "unfurnished",
    water_supply: "present", electricity_connection: "present", parking: "absent", fenced_compound: "present", security_presence: "absent", internet_connection: "absent",
    rent_amount_kobo: 200_000_000, rent_period: "year", upfront_periods: 1, available_from: "2026-01-01", charges: [],
    costs: { annual_equivalent_rent_kobo: 200_000_000, required_upfront_rent_kobo: 200_000_000, mandatory_non_rent_upfront_kobo: 0, required_refundable_deposits_kobo: 0, optional_upfront_kobo: 0, total_mandatory_move_in_kobo: 200_000_000, complete: true },
    photo_ids: [], checks: [], availability_confirmed_on: "2026-12-01", contact_options: [], viewing_address_shared: false,
    street: { road: "tarred_bad", water_source: "borehole", street_flooding: "sometimes" }, street_agreed: { road: 2 }, owner_replies_quickly: true,
  };
  await page.route(`**/api/v1/listings/${id}`, (route) => route.fulfill({ json: listing }));
  await page.goto(`/listings/${id}`);
  // Decision 243: an owner who usually answers within a day is labelled so.
  await expect(page.getByText("Usually replies within a day")).toBeVisible();
  const says = page.getByRole("region", { name: "The owner says" });
  await expect(says).toContainText("DWELLGROUND has not checked these.");
  await expect(says).toContainText("Road: Tarred but in bad shape");
  await expect(says).toContainText("2 renters who viewed agreed");
  await expect(says).toContainText("Water: Borehole");
  await expect(says).toContainText("Rainy season: Water sometimes collects on the street");
  await expect(says).toContainText("No report of flooding does not mean flood-free.");
  await expect(says).not.toContainText("Electricity");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);

  const email = `browser-street-${Date.now()}@example.com`;
  await createViaApi(context.request, email, "Synthetic Street Renter");
  await page.goto(await testMailLink(email, "verify_email"));
  await page.getByRole("button", { name: "Confirm email" }).click();
  await expect(page.getByRole("status")).toContainText("Email verified");
  await signIn(page, email);
  const viewing = "ffffffff-3333-4444-8555-666666666666";
  await page.route(`**/api/v1/auth/viewings/${viewing}`, (route) => route.fulfill({ json: {
    id: viewing, property_id: id, listing_label: null, counterpart: "The owner", role: "tenant", state: "completed", starts_at: "2026-12-05T10:00:00Z",
    proposed_by: "tenant", version: 4, actions: [], needs_response: false, updated_at: "2026-12-05T12:00:00Z",
    address_shared: false, address_available: false, address_views: [], events: [],
  } }));
  await page.route(`**/api/v1/auth/viewings/${viewing}/feedback`, (route) => route.fulfill({ json: { mine: null, can_give: false } }));
  await page.route(`**/api/v1/auth/outcomes/viewing/${viewing}`, (route) => route.fulfill({ status: 404, json: { detail: "Not available." } }));
  const sent: unknown[] = [];
  await page.route(`**/api/v1/auth/viewings/${viewing}/street-check`, async (route) => {
    if (route.request().method() === "POST") {
      sent.push(route.request().postDataJSON());
      return route.fulfill({ json: { answers: listing.street, given: { road: true, street_flooding: false }, can_give: true } });
    }
    return route.fulfill({ json: { answers: listing.street, given: {}, can_give: true } });
  });
  await page.goto(`/account/viewings/${viewing}`);
  const panel = page.getByRole("region", { name: "Was what the owner said right?" });
  await panel.getByRole("group", { name: "Road: Tarred but in bad shape" }).getByText("Right", { exact: true }).click();
  await panel.getByRole("group", { name: "Rainy season: Water sometimes collects on the street" }).getByText("Not right", { exact: true }).click();
  await panel.getByRole("group", { name: "Water: Borehole" }).getByText("I did not check", { exact: true }).click();
  await panel.getByRole("button", { name: "Send", exact: true }).click();
  await expect(panel.getByRole("status")).toContainText("Thank you. Your answers help other renters.");
  expect(sent).toEqual([{ verdicts: [{ fact: "road", answer: "tarred_bad", right: true }, { fact: "street_flooding", answer: "sometimes", right: false }] }]);
  // Only the unchecked answer is still offered.
  await expect(panel.getByRole("group")).toHaveCount(1);
  await expect(panel.getByRole("group", { name: "Water: Borehole" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

test("landlord setup guides unverified accounts and private draft pages reject guests and tenants", async ({ page, context }) => {
  await page.goto("/landlord/properties");
  await expect(page).toHaveURL(/\/login$/);
  const email = `browser-owner-unverified-${Date.now()}@example.com`;
  await createViaApi(context.request, email, "Synthetic Pending Owner");
  await signIn(page, email);
  await page.getByRole("link", { name: "List a house for rent", exact: true }).click();
  await expect(page.getByText(/Verify your email first/)).toBeVisible();
  await expect(page.getByLabel("Current password")).toHaveCount(0);
  expect((await context.request.get("/api/v1/landlord/properties")).status()).toBe(403);
  await page.goto("/landlord/properties");
  await expect(page.locator("main").getByRole("alert")).toContainText("permission");
  await expect(page.getByRole("button", { name: "Start listing my house", exact: true })).toHaveCount(0);
});

test("private rental costs match the SRS, exclude optional charges, preserve cents and reject stale edits", async ({ page, context }) => {
  test.setTimeout(60_000);
  await page.setViewportSize({ width: 360, height: 800 });
  const email = `browser-costs-${Date.now()}@example.com`;
  await createViaApi(context.request, email, "Synthetic Cost Owner");
  await page.goto(await testMailLink(email, "verify_email"));
  await page.getByRole("button", { name: "Confirm email" }).click();
  await expect(page.getByRole("status")).toContainText("Email verified");
  await signIn(page, email);
  async function mutate(url: string, data: unknown) {
    const token = (await (await context.request.get("/api/v1/auth/csrf")).json()).csrf_token;
    return context.request.post(url, { data, headers: { Origin: "http://127.0.0.1:3000", "X-CSRF-Token": token } });
  }
  expect((await mutate("/api/v1/auth/landlord-enrollment", { password, acknowledgement: true })).status()).toBe(200);
  const property = await (await mutate("/api/v1/landlord/properties", { request_id: crypto.randomUUID(), label: "Synthetic Cost Unit" })).json();
  const path = `/landlord/properties/${property.id}/costs`;
  await page.goto(path);
  await expect(page.getByLabel("Rent amount (naira per period)", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Save rental terms", exact: true }).click();
  await expect(page.getByTestId("mandatory-total")).toHaveText("Not complete yet");
  await page.getByLabel("Rent amount (naira per period)", { exact: true }).fill("2000000");
  await page.getByLabel("Rent period", { exact: true }).selectOption("year");
  await page.getByLabel("Required upfront periods", { exact: true }).fill("1");
  await page.getByLabel("Other mandatory charges", { exact: true }).selectOption("none");
  for (let index = 1; index <= 5; index++) {
    await page.getByRole("group", { name: `Charge ${index}`, exact: true }).getByRole("button", { name: "No charge", exact: true }).click();
  }
  for (const [index, amount] of [[1, "100000"], [2, "200000"], [3, "50000"]] as const) {
    const group = page.getByRole("group", { name: `Charge ${index}`, exact: true });
    await group.getByLabel("Full charge amount (naira)", { exact: true }).fill(amount);
    await group.getByLabel("Due before move-in (naira)", { exact: true }).fill(amount);
    await group.getByLabel("Receiving party", { exact: true }).fill("Synthetic owner");
  }
  const deposit = page.getByRole("group", { name: "Charge 1", exact: true });
  await deposit.getByLabel("Refundability", { exact: true }).selectOption("refundable");
  await deposit.getByLabel("Refund conditions", { exact: true }).fill("Refund subject to synthetic inspection.");
  await page.getByRole("button", { name: "Add charge", exact: true }).click();
  const optional = page.getByRole("group", { name: "Charge 6", exact: true });
  await optional.getByLabel("Purpose", { exact: true }).fill("Optional synthetic cleaning");
  await optional.getByLabel("Full charge amount (naira)", { exact: true }).fill("50000");
  await optional.getByLabel("Due before move-in (naira)", { exact: true }).fill("50000");
  await optional.getByLabel("Mandatory charge", { exact: true }).uncheck();
  await page.getByRole("button", { name: "Save rental terms", exact: true }).click();
  await expect(page.getByTestId("mandatory-total")).toHaveText("₦2,350,000.00");
  const current = await (await context.request.get(`/api/v1/landlord/properties/${property.id}/rental-offer`)).json();
  expect(current.offer.costs.required_refundable_deposits_kobo).toBe(10_000_000);
  expect(current.offer.costs.optional_upfront_kobo).toBe(5_000_000);
  const stale = await mutate(`/api/v1/landlord/properties/${property.id}/rental-offer`, { expected_version: 1 });
  expect(stale.status()).toBe(409);
  await page.getByLabel("Rent amount (naira per period)", { exact: true }).fill("2000000.001");
  await page.getByRole("button", { name: "Save rental terms", exact: true }).click();
  await expect(page.locator("main").getByRole("alert")).toContainText("two decimal places");
  await page.getByLabel("Rent amount (naira per period)", { exact: true }).fill("2000000.01");
  await page.getByRole("button", { name: "Save rental terms", exact: true }).click();
  await expect(page.getByTestId("mandatory-total")).toHaveText("₦2,350,000.01");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  expect(await page.evaluate(() => localStorage.length + sessionStorage.length)).toBe(0);
  const shell = await context.request.get(path);
  expect(shell.headers()["cache-control"]).toContain("no-store");
  expect(shell.headers()["referrer-policy"]).toBe("no-referrer");
  expect(await shell.text()).not.toContain("Optional synthetic cleaning");
  await page.reload();
  await expect(page.getByTestId("mandatory-total")).toHaveText("₦2,350,000.01");
  expect((await mutate(`/api/v1/landlord/properties/${property.id}/archive`, { expected_version: 1 })).status()).toBe(200);
  await page.reload();
  await expect(page.getByText(/Archived rental terms are retained/)).toBeVisible();
  await expect(page.getByLabel("Rent amount (naira per period)", { exact: true })).toBeDisabled();
  await expect(page.getByRole("button", { name: "Save rental terms", exact: true })).toHaveCount(0);
});

test("separate visit-photo permission and synthetic quarantine survive lost receipts and owner withdrawal", async ({ page, context, browser, request }) => {
  test.setTimeout(240_000);
  const admin = await browser.newContext({ baseURL: "http://127.0.0.1:3000" });
  const verifier = await browser.newContext({ baseURL: "http://127.0.0.1:3000", viewport: { width: 360, height: 800 } });
  const policy = await browser.newContext({ baseURL: "http://127.0.0.1:3000" });
  const directory = process.env.DWELLGROUND_TEST_MAILBOX;
  if (!directory) throw new Error("Use the guarded browser helper.");
  async function activate(target: Page, filename: string) {
    const invite = JSON.parse(await readFile(path.join(directory!, filename), "utf8")) as { email: string; bootstrap_token: string };
    await target.goto("/staff-setup");
    await target.getByLabel("Staff email").fill(invite.email);
    await target.getByLabel("Password", { exact: true }).fill("Synthetic browser staff passphrase 2026!");
    await target.getByLabel("Activation token", { exact: true }).fill(invite.bootstrap_token);
    await target.getByRole("button", { name: "Start authenticator setup", exact: true }).click();
    const key = await target.getByLabel("Authenticator setup key").textContent();
    await target.getByLabel("Authenticator code", { exact: true }).fill(authenticatorCode(key!));
    await target.getByRole("button", { name: "Confirm authenticator", exact: true }).click();
    await target.getByRole("link", { name: "I have saved my codes — continue", exact: true }).click();
  }
  async function mutate(client: APIRequestContext, url: string, data: unknown) {
    const token = (await (await client.get("/api/v1/auth/csrf")).json()).csrf_token;
    return client.post(url, { data, headers: { Origin: "http://127.0.0.1:3000", "X-CSRF-Token": token } });
  }
  try {
    const adminPage = await admin.newPage();
    const verifierPage = await verifier.newPage();
    await activate(adminPage, "visit-photo-admin-invite.json");
    await activate(verifierPage, "visit-photo-verifier-invite.json");
    await activate(await policy.newPage(), "visit-photo-policy-invite.json");
    const oldPolicy = (await (await policy.request.get("/api/v1/auth/evidence-policy")).json()).version;
    expect((await mutate(policy.request, "/api/v1/auth/evidence-policy", { expected_version: oldPolicy, state: "recorded", processing_reference: "SYNTH-PROCESSING", verification_reference: "SYNTH-VERIFICATION", access_reference: "SYNTH-ACCESS", retention_reference: "SYNTH-RETENTION", incident_reference: "SYNTH-INCIDENT", underlying_approval_confirmed: true, valid_from: new Date(Date.now() - 60000).toISOString(), valid_until: new Date(Date.now() + 86400000).toISOString(), rules: ["identity", "letting_authority", "visit_evidence", "photo_review"].map(category => ({ category, raw_retention_days: 7, outcome_retention_days: 30, reviewer_roles: ["administrator", "property_verifier"], access_seconds: 60 })) })).status()).toBe(200);
    const email = `browser-visit-photo-owner-${Date.now()}@example.com`;
    await createViaApi(context.request, email, "Synthetic Visit Photo Owner");
    await page.goto(await testMailLink(email, "verify_email"));
    await page.getByRole("button", { name: "Confirm email", exact: true }).click();
    await expect(page.getByRole("status")).toContainText("Email verified");
    await signIn(page, email);
    expect((await mutate(context.request, "/api/v1/auth/landlord-enrollment", { password, acknowledgement: true })).status()).toBe(200);
    const parent = await (await mutate(context.request, "/api/v1/landlord/properties", { request_id: crypto.randomUUID(), label: "Synthetic visit unit", property_type: "flat", bedrooms: 0, bathrooms: 1, furnishing: "unfurnished", area_description: "Fictional visit area", description: "Synthetic unit", private_address: "Hidden visit address" })).json();
    const propertyApi = `/api/v1/landlord/properties/${parent.id}`;
    expect((await mutate(context.request, `${propertyApi}/rental-offer`, { expected_version: 0, rent_amount_kobo: 100_000_000, rent_period: "year", upfront_periods: 1, available_from: "2026-10-01", no_other_mandatory_charges: true, charges: ["caution_deposit", "service", "agreement", "estate", "utility_deposit"].map(category => ({ category, purpose: `Synthetic ${category}`, amount_kobo: 0, currency: "NGN", mandatory: true, refundability: "non_refundable", frequency: "once", due_before_move_in_kobo: 0, receiving_party: "Synthetic owner" })) })).status()).toBe(200);
    expect((await mutate(context.request, `${propertyApi}/availability`, { state: "available", expected_version: 0, expected_property_version: 1, expected_offer_version: 1 })).status()).toBe(200);
    const review = await (await context.request.get(`${propertyApi}/review`)).json();
    expect((await mutate(context.request, `${propertyApi}/review/submit`, { expected_version: review.version, expected_context: review.context_digest })).status()).toBe(200);
    const dutyApi = `/api/v1/auth/verification-assignments/${parent.id}`;
    const unassigned = await (await admin.request.get(dutyApi)).json();
    const verifierId = (await (await verifier.request.get("/api/v1/auth/me")).json()).id;
    const expected = (value: { version: number; review_version: number; context_digest: string }) => ({ expected_version: value.version, expected_review_version: value.review_version, expected_context: value.context_digest });
    const assigned = await mutate(admin.request, `${dutyApi}/assign`, { ...expected(unassigned), assignee_id: verifierId, due_at: new Date(Date.now() + 3600000).toISOString() });
    expect(assigned.status()).toBe(200);
    expect((await mutate(verifier.request, `${dutyApi}/respond`, { ...expected(await assigned.json()), action: "accepted", reason: null })).status()).toBe(200);
    const visitApi = `/api/v1/auth/field-visits/${parent.id}`;
    const unplanned = await (await verifier.request.get(visitApi)).json();
    const start = new Date(Date.now() + 20000);
    const visitExpected = (value: { version: number; assignment_version: number; review_version: number; context_digest: string }) => ({ ...expected(value), expected_assignment_version: value.assignment_version });
    const proposed = await mutate(verifier.request, visitApi, { ...visitExpected(unplanned), starts_at: start.toISOString(), ends_at: new Date(start.getTime() + 120000).toISOString() });
    expect(proposed.status()).toBe(200);
    expect((await mutate(context.request, `${propertyApi}/field-visit`, { ...visitExpected(await proposed.json()), action: "consented" })).status()).toBe(200);
    await page.bringToFront();
    await page.setViewportSize({ width: 360, height: 800 });
    const shell = await page.goto(`/landlord/properties/${parent.id}/visit-photos`);
    expect(shell?.headers()["cache-control"]).toContain("no-store");
    expect(shell?.headers()["referrer-policy"]).toBe("no-referrer");
    await expect(page.getByTestId("visit-photo-consent")).toContainText("not permitted");
    await expect(page.getByRole("button", { name: "Permit private visit photographs", exact: true })).toBeDisabled();
    await page.getByRole("checkbox", { name: "I separately permit private visit photographs" }).check();
    await page.route("**/visit-photo-consent", async route => { if (route.request().method() === "POST") { await route.fetch(); await route.abort("failed"); } else await route.continue(); });
    await page.getByRole("button", { name: "Permit private visit photographs", exact: true }).click();
    await expect(page.locator("main").getByRole("alert")).toContainText("check whether the action was recorded");
    await page.unroute("**/visit-photo-consent");
    await page.getByRole("button", { name: "Reload visit-photo details", exact: true }).click();
    await expect(page.getByTestId("visit-photo-consent")).toContainText("permitted");
    await verifierPage.bringToFront();
    await verifierPage.goto(`/account/visit-photos/${parent.id}`);
    await expect(verifierPage.getByRole("button", { name: "Upload to private quarantine", exact: true })).toBeVisible({ timeout: 30000 });
    await verifierPage.getByLabel("Generated test image", { exact: true }).setInputFiles(path.join(directory, "synthetic-review-photo.png"));
    await expect(verifierPage.getByRole("button", { name: "Upload to private quarantine", exact: true })).toBeDisabled();
    await verifierPage.getByRole("checkbox", { name: "I am submitting a generated test photograph" }).check();
    await verifierPage.route("**/api/v1/auth/visit-photos/*/*/*/upload", async route => { await route.fetch(); await route.abort("failed"); });
    const interruptedUpload = verifierPage.waitForEvent("requestfailed", upload => upload.method() === "POST" && upload.url().includes("/api/v1/auth/visit-photos/") && upload.url().endsWith("/upload"));
    await verifierPage.getByRole("button", { name: "Upload to private quarantine", exact: true }).click();
    await interruptedUpload;
    await expect(verifierPage.locator("main").getByRole("alert")).toContainText("check whether the action was recorded");
    await verifierPage.unroute("**/api/v1/auth/visit-photos/*/*/*/upload");
    await verifierPage.getByRole("button", { name: "Reload visit-photo details", exact: true }).click();
    await expect(verifierPage.getByTestId("visit-photo-record")).toHaveCount(1);
    await expect(verifierPage.getByTestId("visit-photo-record")).toContainText("quarantined");
    await expect.poll(async () => {
      const response = await verifier.request.get(`/api/v1/auth/visit-photos/${parent.id}`);
      return (await response.json()).items[0].scan_state;
    }, { timeout: 30_000 }).toBe("scanned");
    await verifierPage.getByRole("button", { name: "Reload visit-photo details", exact: true }).click();
    await expect(verifierPage.getByTestId("visit-photo-record")).toContainText("Scan status: scanned");
    await expect.poll(async () => (await (await verifier.request.get(`/api/v1/auth/visit-photos/${parent.id}`)).json()).items[0].preparation_state, { timeout: 30000 }).toBe("ready");
    await verifierPage.reload();
    await expect(verifierPage.getByTestId("visit-photo-record")).toContainText("Preparation status: ready");
    await expect(verifierPage.locator("main img")).toHaveCount(0);
    expect((await request.get(`/api/v1/auth/visit-photos/${parent.id}`)).status()).toBe(401);
    expect((await admin.request.get(`/api/v1/auth/visit-photos/${parent.id}`)).status()).toBe(403);
    const accessApi = `/api/v1/auth/visit-photo-access/${parent.id}`;
    expect((await request.get(accessApi)).status()).toBe(401);
    expect((await context.request.get(accessApi)).status()).toBe(403);
    const viewerShell = await verifierPage.goto(`/account/visit-photo-review/${parent.id}`);
    expect(viewerShell?.headers()["cache-control"]).toContain("no-store");
    expect(viewerShell?.headers()["referrer-policy"]).toBe("no-referrer");
    await expect(verifierPage.getByRole("heading", { name: "Temporary visit-photo review", exact: true })).toBeVisible();
    await expect(verifierPage.getByLabel("Review category", { exact: true })).toHaveCount(0);
    await verifierPage.route("**/visit-photo-access/*/grants", async route => { await route.fetch(); await route.abort("failed"); });
    await verifierPage.getByRole("button", { name: "View image 1 (page 1)", exact: true }).click();
    await expect(verifierPage.locator("main").getByRole("alert")).toContainText("request may have been recorded");
    await expect(verifierPage.getByAltText("Private review image", { exact: true })).toHaveCount(0);
    await verifierPage.unroute("**/visit-photo-access/*/grants");
    await verifierPage.getByRole("button", { name: "Reload review access", exact: true }).click();
    const issued = verifierPage.waitForResponse(response => response.request().method() === "POST" && response.url().endsWith(`/visit-photo-access/${parent.id}/grants`));
    await verifierPage.getByRole("button", { name: "View image 1 (page 1)", exact: true }).click();
    const grant = await (await issued).json() as { id: string };
    await expect(verifierPage.getByAltText("Private review image", { exact: true })).toHaveAttribute("src", /^blob:/);
    await expect.poll(() => verifierPage.getByAltText("Private review image", { exact: true }).evaluate(image => (image as HTMLImageElement).naturalWidth)).toBeGreaterThan(0);
    await verifierPage.getByRole("button", { name: "Close image and revoke access", exact: true }).click();
    await expect(verifierPage.getByRole("status")).toContainText("access revoked");
    await expect(verifierPage.getByAltText("Private review image", { exact: true })).toHaveCount(0);
    expect((await mutate(verifier.request, `/api/v1/auth/visit-photo-access/grants/${grant.id}/read`, {})).status()).toBe(409);
    await verifierPage.getByRole("button", { name: "View image 1 (page 1)", exact: true }).click();
    await expect(verifierPage.getByAltText("Private review image", { exact: true })).toBeVisible();
    await verifierPage.evaluate(() => window.dispatchEvent(new Event("pagehide")));
    await expect(verifierPage.getByAltText("Private review image", { exact: true })).toHaveCount(0);
    await verifierPage.getByRole("button", { name: "Reload review access", exact: true }).click();
    await verifierPage.getByRole("button", { name: "View image 1 (page 1)", exact: true }).click();
    await expect(verifierPage.getByAltText("Private review image", { exact: true })).toBeVisible();
    await verifierPage.goto(`/account/verification-findings/${parent.id}`);
    await verifierPage.getByLabel("Independent check", { exact: true }).selectOption("property_visit");
    await verifierPage.getByLabel("Observation", { exact: true }).selectOption("supports_review");
    await expect(verifierPage.getByRole("link", { name: "Open visit-photo viewer", exact: true })).toBeVisible();
    await verifierPage.getByLabel("Supporting prepared image", { exact: true }).selectOption({ label: "Visit photograph 1" });
    await verifierPage.getByRole("checkbox", { name: "I reviewed this photograph from my own visit" }).check();
    await verifierPage.getByRole("button", { name: "Save preliminary finding", exact: true }).click();
    await expect(verifierPage.getByTestId("finding-status")).toContainText("draft");
    await verifierPage.getByRole("button", { name: "Submit finding for later review", exact: true }).click();
    await expect(verifierPage.getByTestId("finding-status")).toContainText("submitted");
    await expect(verifierPage.getByTestId("finding-status")).toContainText("Unreviewed");
    await expect(verifierPage.getByText("Observation: Supports further review", { exact: true })).toBeVisible();
    const reviewShell = await adminPage.goto(`/account/finding-reviews/${parent.id}`);
    expect(reviewShell?.headers()["cache-control"]).toContain("no-store");
    const visitReview = adminPage.getByRole("region", { name: "Independent property visit", exact: true });
    await expect(adminPage.getByTestId("review-property_visit")).toContainText("Not yet reviewed");
    await expect(visitReview).toContainText("Review this source yourself before accepting.");
    await expect(visitReview.getByRole("button", { name: "Accept finding", exact: true })).toBeDisabled();
    expect((await verifier.request.get(`/api/v1/auth/finding-reviews/${parent.id}`)).status()).toBe(403);
    await adminPage.goto(`/account/visit-photo-review/${parent.id}`);
    await adminPage.getByRole("button", { name: "View image 1 (page 1)", exact: true }).click();
    await expect(adminPage.getByAltText("Private review image", { exact: true })).toBeVisible();
    await adminPage.goto(`/account/finding-reviews/${parent.id}`);
    await expect(visitReview).toContainText("You reviewed this source in this session.");
    await visitReview.getByRole("button", { name: "Accept finding", exact: true }).click();
    await expect(adminPage.getByText("Finding accepted. The listing is still not published.", { exact: true })).toBeVisible();
    await expect(adminPage.getByTestId("review-property_visit")).toContainText("Check passed");
    await verifierPage.reload();
    await verifierPage.getByLabel("Independent check", { exact: true }).selectOption("property_visit");
    await expect(verifierPage.getByTestId("finding-status")).toContainText("Accepted by administrator");
    await expect(verifierPage.getByText("Check passed while this accepted finding stays current.", { exact: false })).toBeVisible();
    const payShell = await adminPage.goto(`/account/verification-compensation/${parent.id}`);
    expect(payShell?.headers()["cache-control"]).toContain("no-store");
    expect((await page.request.get(`/api/v1/auth/verification-compensation/${parent.id}`)).status()).toBe(403);
    await adminPage.getByLabel("Agreed amount in naira", { exact: true }).fill("15000");
    await adminPage.getByRole("button", { name: "Record agreement", exact: true }).click();
    await expect(adminPage.getByText("Compensation record updated. No money was moved by this app.", { exact: true })).toBeVisible();
    await expect(adminPage.locator("[data-testid^='compensation-']")).toContainText("Agreed, waiting for the verifier");
    await verifierPage.goto(`/account/verification-compensation/${parent.id}`);
    await expect(verifierPage.locator("[data-testid^='compensation-']")).toContainText("₦15,000");
    await verifierPage.getByRole("button", { name: "Acknowledge amount", exact: true }).click();
    await expect(verifierPage.locator("[data-testid^='compensation-']")).toContainText("Acknowledged by the verifier");
    await adminPage.reload();
    await expect(adminPage.getByText("Reviewed checks: 1 of 4", { exact: true })).toBeVisible();
    await expect(adminPage.getByRole("button", { name: "Approve for payment", exact: true })).toBeDisabled();
    const decisionShell = await adminPage.goto(`/account/publication-decisions/${parent.id}`);
    expect(decisionShell?.headers()["cache-control"]).toContain("no-store");
    await expect(adminPage.getByTestId("publication-state")).toHaveText("Not approved");
    await expect(adminPage.getByText("Identity, authority, photo/location and visit checks must all be passed and current.", { exact: true }).first()).toBeVisible();
    await expect(adminPage.getByRole("button", { name: "Approve for publication", exact: true })).toBeDisabled();
    expect((await page.request.get(`/api/v1/auth/publication-decisions/${parent.id}`)).status()).toBe(403);
    const ownerStatus = await page.request.get(`/api/v1/landlord/properties/${parent.id}/publication`);
    expect(ownerStatus.status()).toBe(200);
    expect((await ownerStatus.json()).state).toBe("not_approved");
    // An unapproved listing looks exactly like an unknown one to the public.
    const publicListing = await page.request.get(`/api/v1/listings/${parent.id}`);
    expect(publicListing.status()).toBe(404);
    expect(publicListing.headers()["cache-control"]).toContain("no-store");
    const visitor = await page.context().newPage();
    await visitor.goto("/");
    // SRS 32: a bottom menu on every page marks the current section by weight and underline, not colour alone.
    const menu = visitor.getByRole("navigation", { name: "Main", exact: true });
    await expect(menu.getByRole("link")).toHaveText(["Home", "Rent", "Areas", "Saved", "Account"]);
    await expect(menu.getByRole("link", { name: "Home", exact: true })).toHaveAttribute("aria-current", "page");
    await visitor.getByRole("link", { name: "Browse rentals", exact: true }).click();
    await expect(visitor.getByRole("heading", { name: "Rentals", exact: true })).toBeVisible();
    await expect(menu.getByRole("link", { name: "Rent", exact: true })).toHaveAttribute("aria-current", "page");
    await expect(visitor.getByText("No rentals are published yet.", { exact: false })).toBeVisible();
    // Decision 217: areas are tap links that show houses at once; the rest fold under "More filters".
    await expect(visitor.getByRole("navigation", { name: "Areas", exact: true }).getByRole("link", { name: "All areas", exact: true })).toHaveAttribute("aria-current", "page");
    // Filters are a plain GET form; an empty filtered search says so honestly.
    const searchForm = visitor.getByRole("form", { name: "Search rentals" });
    await expect(searchForm).toBeHidden();
    await visitor.getByText("More filters", { exact: true }).click();
    await searchForm.getByLabel("Bedrooms at least").selectOption("2");
    await searchForm.getByLabel("Total move-in budget (₦)").fill("3000000");
    await searchForm.getByRole("button", { name: "Show houses", exact: true }).click();
    await expect(visitor).toHaveURL(/min_bedrooms=2.*max_move_in=3000000/);
    await expect(visitor.getByText("No published rentals match these filters.", { exact: false })).toBeVisible();
    await visitor.goto("/listings?area=00000000-0000-4000-8000-000000000000");
    await expect(visitor.getByText("DWELLGROUND is not open in this area yet", { exact: false })).toBeVisible();
    expect(await visitor.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    const savedShell = await visitor.goto("/account/saved-listings");
    expect(savedShell?.headers()["cache-control"]).toContain("no-store");
    await expect(visitor.getByRole("heading", { name: "Saved rentals", exact: true })).toBeVisible();
    await expect(menu.getByRole("link", { name: "Saved", exact: true })).toHaveAttribute("aria-current", "page");
    await expect(visitor.getByText("You have not saved any rentals.", { exact: false })).toBeVisible();
    const enquiriesShell = await visitor.goto("/account/enquiries");
    expect(enquiriesShell?.headers()["cache-control"]).toContain("no-store");
    await expect(visitor.getByRole("heading", { name: "Messages", exact: true })).toBeVisible();
    await expect(visitor.getByText("You have no messages yet.", { exact: false })).toBeVisible();
    await visitor.goto(`/account/enquiries/${parent.id}`);
    await expect(visitor.locator("main").getByRole("alert")).toHaveText("This enquiry is not available.");
    const viewingsShell = await visitor.goto("/account/viewings");
    expect(viewingsShell?.headers()["cache-control"]).toContain("no-store");
    await expect(visitor.getByRole("heading", { name: "Viewings", exact: true })).toBeVisible();
    await expect(visitor.getByText("You have no viewings yet.", { exact: false })).toBeVisible();
    await visitor.goto(`/account/viewings/${parent.id}`);
    await expect(visitor.locator("main").getByRole("alert")).toHaveText("This viewing is not available.");
    // The account page shows renting pages as big buttons; rare items sit under More (decision 207).
    await visitor.goto("/account");
    const renting = visitor.getByRole("navigation", { name: "Quick actions", exact: true });
    await expect(renting.getByRole("link", { name: "Messages", exact: true })).toBeVisible();
    await expect(renting.getByRole("link", { name: "Viewings", exact: true })).toBeVisible();
    await expect(visitor.getByText("Property listings are not available yet", { exact: false })).toHaveCount(0);
    await expect(menu.getByRole("link", { name: "Account", exact: true })).toHaveAttribute("aria-current", "page");
    const reportsShell = await visitor.goto("/account/reports");
    expect(reportsShell?.headers()["cache-control"]).toContain("no-store");
    await expect(visitor.getByRole("heading", { name: "Your reports", exact: true })).toBeVisible();
    await expect(visitor.getByText("You have not filed any reports.", { exact: false })).toBeVisible();
    // Only administrators see the moderation queue.
    expect((await visitor.request.get("/api/v1/auth/moderation/reports")).status()).toBe(403);
    const moderation = await adminPage.context().newPage();
    const moderationShell = await moderation.goto("/account/moderation");
    expect(moderationShell?.headers()["cache-control"]).toContain("no-store");
    await expect(moderation.getByRole("heading", { name: "Reports and moderation", exact: true })).toBeVisible();
    // Decision 225: the page opens on renter activity, with stages only.
    await expect(moderation.getByRole("heading", { name: "Renter activity", exact: true })).toBeVisible();
    await expect(moderation.getByText("Messages, names and phone numbers stay private.", { exact: false })).toBeVisible();
    await moderation.getByRole("tab", { name: "Open reports", exact: true }).click();
    await expect(moderation.getByText("No reports here.", { exact: true })).toBeVisible();
    await moderation.getByRole("tab", { name: "Rental outcomes", exact: true }).click();
    await expect(moderation.getByText("No rental outcomes are waiting for review.", { exact: true })).toBeVisible();
    const deliveriesShell = await moderation.goto("/account/notice-deliveries");
    expect(deliveriesShell?.headers()["cache-control"]).toContain("no-store");
    await expect(moderation.getByRole("heading", { name: "Notice deliveries", exact: true })).toBeVisible();
    await expect(moderation.getByText("No failed deliveries.", { exact: true })).toBeVisible();
    await moderation.close();
    expect((await visitor.request.get("/api/v1/auth/notice-deliveries")).status()).toBe(403);
    const noticesShell = await visitor.goto("/account/notifications");
    expect(noticesShell?.headers()["cache-control"]).toContain("no-store");
    await expect(visitor.getByRole("heading", { name: "Notifications", exact: true })).toBeVisible();
    await expect(visitor.getByText("You have no notifications yet.", { exact: true })).toBeVisible();
    await expect(visitor.getByRole("heading", { name: "How we tell you", exact: true })).toBeVisible();
    await visitor.goto(`/listings/${parent.id}`);
    await expect(visitor.locator("main").getByRole("alert")).toHaveText("This listing is not available.");
    expect(await visitor.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    await visitor.close();
    await verifierPage.goto(`/account/visit-photo-review/${parent.id}`);
    await page.bringToFront();
    await page.getByRole("button", { name: "Reload visit-photo details", exact: true }).click();
    await page.getByRole("button", { name: "Withdraw photo permission", exact: true }).click();
    await expect(page.getByTestId("visit-photo-record")).toContainText("withdrawn");
    await expect(page.getByTestId("visit-photo-record")).toContainText("Scan status: cancelled");
    await expect(page.getByTestId("visit-photo-record")).toContainText("Preparation status: cancelled");
    await verifierPage.bringToFront();
    await verifierPage.getByRole("button", { name: "Reload review access", exact: true }).click();
    await expect(verifierPage.getByAltText("Private review image", { exact: true })).toHaveCount(0);
    await expect(verifierPage.getByRole("button", { name: "View image 1 (page 1)", exact: true })).toHaveCount(0);
    await verifierPage.goto(`/account/visit-photos/${parent.id}`);
    await expect(verifierPage.getByTestId("visit-photo-record")).toContainText("Preparation status: cancelled");
    for (const target of [page, verifierPage]) {
      expect(await target.evaluate(() => localStorage.length + sessionStorage.length)).toBe(0);
      expect(await target.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    }
    await page.evaluate(() => window.dispatchEvent(new Event("pagehide")));
    await expect(page.getByTestId("visit-photo-record")).toHaveCount(0);
  } finally { await admin.close(); await verifier.close(); await policy.close(); }
});

test("area guides stay honest when empty, show only reviewed notes and reject fares, times and contact details", async ({ page, browser }) => {
  test.setTimeout(180_000);
  await page.setViewportSize({ width: 360, height: 800 });
  const directory = process.env.DWELLGROUND_TEST_MAILBOX;
  if (!directory) throw new Error("Use the isolated browser helper.");
  const contexts = await Promise.all([1, 2, 3, 4].map(() => browser.newContext({ baseURL: "http://127.0.0.1:3000" })));
  try {
    const [admin, geography, reader, tenant] = await Promise.all(contexts.map(item => item.newPage()));
    await reader.setViewportSize({ width: 360, height: 800 });
    await tenant.setViewportSize({ width: 360, height: 800 });
    const lagosDate = (days: number) => new Date(Date.now() + 3_600_000 + days * 86_400_000).toISOString().slice(0, 10);
    async function activate(target: Page, filename: string) {
      const invite = JSON.parse(await readFile(path.join(directory!, filename), "utf8")) as { email: string; bootstrap_token: string };
      await target.goto("/staff-setup");
      await target.getByLabel("Staff email").fill(invite.email);
      await target.getByLabel("Password", { exact: true }).fill("Synthetic browser staff passphrase 2026!");
      await target.getByLabel("Activation token", { exact: true }).fill(invite.bootstrap_token);
      await target.getByRole("button", { name: "Start authenticator setup" }).click();
      const key = await target.getByLabel("Authenticator setup key").textContent();
      await target.getByLabel("Authenticator code", { exact: true }).fill(authenticatorCode(key!));
      await target.getByRole("button", { name: "Confirm authenticator" }).click();
      await target.getByRole("link", { name: "I have saved my codes — continue" }).click();
      await accountItem(target, "Account security");
    }
    await activate(geography, "area-geography-invite.json");
    async function mutate(url: string, data: unknown) {
      const client = contexts[1].request;
      const token = (await (await client.get("/api/v1/auth/csrf")).json()).csrf_token;
      const response = await client.post(url, { data, headers: { Origin: "http://127.0.0.1:3000", "X-CSRF-Token": token } });
      expect(response.ok()).toBeTruthy();
      return response.json() as Promise<{ id: string }>;
    }
    const place = (kind: string, parent: string | null, label: string) => mutate("/api/v1/auth/geography", { request_id: crypto.randomUUID(), kind, parent_id: parent, label });
    async function pilotVersion() { return (await (await contexts[1].request.get("/api/v1/auth/pilot")).json()).version as number; }
    await mutate("/api/v1/auth/pilot", { state: "draft", expected_version: await pilotVersion() });
    await reader.goto("/areas");
    await expect(reader.getByRole("status")).toContainText("No area guides are available yet");
    const country = await place("country", null, "Area Browser Country");
    const region = await place("region", country.id, "Area Browser FCT");
    const first = await place("neighborhood", region.id, "Area Browser Dawaki");
    const second = await place("neighborhood", region.id, "Area Browser Gwarinpa");
    await mutate("/api/v1/auth/pilot", { state: "approved", region_id: region.id, neighborhood_ids: [first.id, second.id], property_types: ["flat"], information_categories: ["road_access", "commuting", "water"], coverage_reference: "SYNTH-COVERAGE-01", verification_reference: "SYNTH-VERIFY-01", responsibility_reference: "SYNTH-ROLES-01", privacy_reference: "SYNTH-PRIVACY-01", fct_confirmed: true, operating_decision_confirmed: true, valid_from: new Date(Date.now() - 60_000).toISOString(), valid_until: new Date(Date.now() + 86_400_000).toISOString(), expected_version: await pilotVersion() });
    await activate(page, "area-reporter-invite.json");
    // Other journeys also create field reporters; assign this journey's own one.
    const reporterId = (await (await page.request.get("/api/v1/auth/me")).json()).id as string;
    await page.getByRole("link", { name: "Area observations", exact: true }).click();
    const shell = await page.goto("/account/area-observations");
    expect(shell?.headers()["cache-control"]).toContain("no-store");
    await expect(page.getByText("You have no open assignments", { exact: false })).toBeVisible();
    await activate(admin, "area-admin-invite.json");
    await admin.getByRole("link", { name: "Reporter assignments", exact: true }).click();
    await admin.getByLabel("Field reporter").selectOption(reporterId);
    await admin.getByLabel("Place").selectOption({ label: "Area Browser Dawaki" });
    await admin.getByLabel("Category").selectOption("commuting");
    await admin.getByLabel("Due date").fill(lagosDate(14));
    await admin.getByRole("button", { name: "Assign reporter", exact: true }).click();
    await expect(admin.getByRole("status")).toContainText("Assignment created");
    await page.reload();
    await page.getByLabel("Assignment").selectOption({ index: 1 });
    await page.getByLabel("Observation date").fill(lagosDate(0));
    await page.getByLabel("Written note").fill("The trip into town takes 45 minutes and costs 500 naira.");
    await page.getByRole("button", { name: "Submit note", exact: true }).click();
    await expect(page.locator("main").getByRole("alert")).toContainText("fares");
    const note = "Morning traffic builds towards the expressway from the main junction.";
    await page.getByLabel("Written note").fill(note);
    await page.getByRole("button", { name: "Submit note", exact: true }).click();
    await expect(page.getByRole("status")).toContainText("independent review");
    await expect(page.locator("article")).toContainText("Awaiting review");
    // Decision 182: the server draws the guide into the page itself, so slow phones
    // do not wait for the app code and a second read before seeing it.
    const guideHtml = await (await reader.request.get(`/areas/${first.id}`)).text();
    expect(guideHtml).toContain("Area Browser Dawaki");
    expect(guideHtml).not.toContain("Loading area guide…");
    await reader.goto(`/areas/${first.id}`);
    await expect(reader.getByText("No reviewed notes are available for this area yet.")).toBeVisible();
    await expect(reader.locator("li", { hasText: "Commuting notes" })).toContainText("Not assessed");
    await admin.goto("/account/security");
    await admin.getByRole("link", { name: "Area observation review", exact: true }).click();
    await admin.getByRole("button", { name: "Reject note", exact: true }).click();
    await expect(admin.locator("main").getByRole("alert")).toContainText("Choose a reason");
    await admin.getByRole("button", { name: "Approve note", exact: true }).click();
    await expect(admin.getByRole("status")).toContainText("Note approved");
    await reader.reload();
    await expect(reader.locator("article")).toContainText(note);
    await expect(reader.locator("article")).toContainText("Field reporter");
    await expect(reader.getByText("No report of flooding does not mean flood-free", { exact: false })).toBeVisible();
    await expect(reader.locator("li", { hasText: "Water arrangements" })).toContainText("Not assessed");
    await expect(reader.locator("body")).not.toContainText("@example.com");
    expect(await reader.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    await reader.goto("/");
    await reader.getByRole("link", { name: "Explore areas", exact: true }).click();
    await expect(reader.getByRole("link", { name: "Area Browser Dawaki", exact: true })).toBeVisible();
    const email = `browser-area-tenant-${Date.now()}@example.com`;
    await createViaApi(contexts[3].request, email, "Synthetic Area Resident");
    await tenant.goto(await testMailLink(email, "verify_email"));
    await tenant.getByRole("button", { name: "Confirm email" }).click();
    await expect(tenant.getByRole("status")).toContainText("Email verified");
    await signIn(tenant, email);
    await tenant.goto(`/areas/${first.id}`);
    await tenant.getByRole("link", { name: "Request a correction", exact: true }).click();
    await tenant.getByLabel("What is the problem?").selectOption("outdated");
    const objection = "The junction was closed for repairs when I passed through this week.";
    await tenant.getByLabel("Explain what you saw").fill(objection);
    await tenant.getByRole("button", { name: "Send request", exact: true }).click();
    await expect(tenant.getByRole("status")).toContainText("Request received");
    await expect(tenant.locator("article")).toContainText("Received");
    await reader.goto(`/areas/${first.id}`);
    await expect(reader.locator("article")).toContainText("Dispute state: Undisputed");
    await expect(reader.locator("body")).not.toContainText(objection);
    await admin.goto("/account/security");
    await admin.getByRole("link", { name: "Area correction requests", exact: true }).click();
    await expect(admin.locator("article")).toContainText(objection);
    await expect(admin.locator("article")).not.toContainText(email);
    await admin.getByRole("button", { name: "Mark under review", exact: true }).click();
    await expect(admin.getByRole("status")).toContainText("Under review");
    await reader.reload();
    await expect(reader.locator("article")).toContainText("Dispute state: Under review");
    await admin.getByRole("button", { name: "Uphold request", exact: true }).click();
    await expect(admin.getByRole("status")).toContainText("Request upheld");
    await reader.reload();
    await expect(reader.locator("article")).toContainText("Dispute state: Disputed");
    await expect(reader.locator("article")).toContainText("Corroboration: One source");
    await admin.goto("/account/area-assignments");
    await admin.getByRole("button", { name: "Assign a recheck", exact: true }).click();
    await admin.getByLabel("Field reporter").selectOption(reporterId);
    await admin.getByLabel("Due date").fill(lagosDate(7));
    await admin.getByRole("button", { name: "Assign recheck", exact: true }).click();
    await expect(admin.getByRole("status")).toContainText("Assignment created");
    await page.reload();
    await page.getByLabel("Assignment").selectOption({ index: 1 });
    await expect(page.getByText("Note to recheck:", { exact: false })).toContainText(note);
    await page.getByLabel("Observation date").fill(lagosDate(0));
    const corrected = "The junction reopened after repairs and morning traffic now moves slowly past it.";
    await page.getByLabel("Written note").fill(corrected);
    await page.getByRole("button", { name: "Submit correction", exact: true }).click();
    await expect(page.getByRole("status")).toContainText("independent review");
    await admin.goto("/account/area-reviews");
    await admin.getByRole("button", { name: "Approve note", exact: true }).click();
    await expect(admin.getByRole("status")).toContainText("Note approved");
    await reader.reload();
    await expect(reader.locator("article")).toContainText(corrected);
    await expect(reader.locator("article")).toContainText("Corrected note");
    await expect(reader.locator("article")).toContainText("Dispute state: Undisputed");
    await expect(reader.locator("body")).not.toContainText(note);
    await tenant.reload();
    await expect(tenant.locator("article")).toContainText("Upheld");
    expect(await reader.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    expect(await tenant.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  } finally { await Promise.all(contexts.map(item => item.close())); }
});

test("short stays are hidden while renting is finished and their saved answers stay private", async ({ page, context }) => {
  // Decision 190: the site shows only renting, listing a house for rent and area insights.
  await page.setViewportSize({ width: 360, height: 800 });
  await page.goto("/");
  await expect(page.locator("main")).not.toContainText(/short stay|hotel/i);
  const email = `browser-stay-${Date.now()}@example.com`;
  await createViaApi(context.request, email, "Synthetic Stay Visitor");
  await signIn(page, email);
  await expect(page.getByRole("navigation", { name: "Quick actions", exact: true })).toBeVisible();
  await expect(page.getByRole("region", { name: "A quick question (optional)" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Answer the short-stay question" })).toHaveCount(0);
  await expect(page.locator("main")).not.toContainText(/short stay|short-stay/i);
  // The built API keeps its rules: an owner-only answer and staff-only totals.
  expect((await (await context.request.get("/api/v1/auth/stay-demand")).json()).answer).toBeNull();
  expect((await context.request.get("/api/v1/auth/moderation/stay-demand")).status()).toBe(403);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});
