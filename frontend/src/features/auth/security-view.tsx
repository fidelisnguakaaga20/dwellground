"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { GoogleConnection } from "@/features/auth/google";

type Security = { roles: string[]; permissions: string[]; staff_mfa: boolean };
type Audit = { items: { id: string; action: string; created_at: string }[]; page: number; page_size: number };

export function SecurityView() {
  const [security, setSecurity] = useState<Security | null>(null);
  const [error, setError] = useState("");
  const [audit, setAudit] = useState<Audit | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    const load = async () => {
      try {
        const response = await fetch("/api/v1/auth/security", { cache: "no-store", credentials: "same-origin", signal: controller.signal });
        if (response.status === 401) { window.location.replace("/login"); return; }
        if (!response.ok) throw new Error();
        const body = await response.json() as Security;
        if (!controller.signal.aborted) { setSecurity(body); setAudit(null); setError(""); }
      } catch { if (!controller.signal.aborted) { setSecurity(null); setAudit(null); setError("Unable to load security settings. Please try again."); } }
    };
    void load();
    const refresh = () => { void load(); };
    const hide = () => { setSecurity(null); setAudit(null); };
    window.addEventListener("focus", refresh);
    window.addEventListener("pageshow", refresh);
    window.addEventListener("pagehide", hide);
    return () => { controller.abort(); window.removeEventListener("focus", refresh); window.removeEventListener("pageshow", refresh); window.removeEventListener("pagehide", hide); };
  }, []);

  async function loadAudit(page: number) {
    setBusy(true);
    setError("");
    try {
      const response = await fetch(`/api/v1/auth/security/audit?page=${page}&page_size=20`, { cache: "no-store", credentials: "same-origin" });
      if (!response.ok) { setAudit(null); throw new Error(); }
      setAudit(await response.json() as Audit);
    } catch { setError("Audit access is unavailable. Check your current session and permissions."); }
    finally { setBusy(false); }
  }

  return <>
    <h1 className="text-2xl font-semibold">Account security</h1>
    {error && <p role="alert" className="mt-4 text-sm text-red-900">{error}</p>}
    {!security ? <p className="mt-6">Loading security details…</p> : <>
      <p className="mt-6 text-sm">{security.staff_mfa ? "Staff MFA is active for this session. Staff sessions last up to 12 hours with a 15-minute idle limit." : "You are signed in with an ordinary account."}</p>
      {!security.staff_mfa && <GoogleConnection />}
      {security.staff_mfa && <p className="mt-3 text-sm text-stone-600">Use your authenticator at sign-in. If it is unavailable, use one saved backup code. Factor replacement and new backup-code sets are not available yet.</p>}
      {security.permissions.includes("ordinary_accounts:manage") && <Link href="/account/administration" className="mt-5 block text-sm text-emerald-900 underline">Manage ordinary accounts</Link>}
      {security.permissions.includes("listing_review:triage") && <Link href="/account/listing-reviews" className="mt-5 block text-sm text-emerald-900 underline">Preliminary listing triage</Link>}
      {security.permissions.includes("staff:manage") && <Link href="/account/staff" className="mt-5 block text-sm text-emerald-900 underline">Staff accounts</Link>}
      {security.permissions.includes("geography:manage") && <Link href="/account/geography" className="mt-5 block text-sm text-emerald-900 underline">Provisional location catalog</Link>}
      {security.permissions.includes("area_observations:submit") && <Link href="/account/area-observations" className="mt-5 block text-sm text-emerald-900 underline">Area observations</Link>}
      {security.permissions.includes("area_observations:review") && <Link href="/account/area-reviews" className="mt-5 block text-sm text-emerald-900 underline">Area observation review</Link>}
      {security.permissions.includes("area_observations:review") && <Link href="/account/area-assignments" className="mt-5 block text-sm text-emerald-900 underline">Reporter assignments</Link>}
      {security.permissions.includes("area_observations:review") && <Link href="/account/area-correction-reviews" className="mt-5 block text-sm text-emerald-900 underline">Area correction requests</Link>}
      {(security.permissions.includes("enquiries:ask") || security.permissions.includes("properties:own")) && <Link href="/account/enquiries" className="mt-5 block text-sm text-emerald-900 underline">Enquiries</Link>}
      {(security.permissions.includes("viewings:request") || security.permissions.includes("properties:own")) && <Link href="/account/viewings" className="mt-5 block text-sm text-emerald-900 underline">Viewings</Link>}
      {security.permissions.includes("account:own") && security.roles.length > 0 && security.roles.every(role => role === "tenant" || role === "landlord") && <Link href="/account/reports" className="mt-5 block text-sm text-emerald-900 underline">Your reports</Link>}
      {security.permissions.includes("notifications:operate") && <Link href="/account/notice-deliveries" className="mt-5 block text-sm text-emerald-900 underline">Notice deliveries</Link>}
      {security.permissions.includes("reports:moderate") && <Link href="/account/moderation" className="mt-5 block text-sm text-emerald-900 underline">Reports and moderation</Link>}
      {security.permissions.includes("listings:save") &&<Link href="/account/saved-listings" className="mt-5 block text-sm text-emerald-900 underline">Saved rentals</Link>}
      {security.permissions.includes("area_corrections:submit") &&<Link href="/account/area-corrections" className="mt-5 block text-sm text-emerald-900 underline">Your correction requests</Link>}
      {security.permissions.includes("pilot:manage") && <Link href="/account/pilot" className="mt-5 block text-sm text-emerald-900 underline">Pilot operating decisions</Link>}
      {security.permissions.includes("evidence_policy:manage") && <Link href="/account/evidence-policy" className="mt-5 block text-sm text-emerald-900 underline">Evidence access and retention policy</Link>}
      {(security.permissions.includes("verification:assign") || security.permissions.includes("verification:respond")) && <Link href="/account/verification-assignments" className="mt-5 block text-sm text-emerald-900 underline">Preliminary verification assignments</Link>}
      {security.permissions.includes("auth_audit:read") && <div className="mt-6">
        <button onClick={() => void loadAudit(1)} disabled={busy} className="rounded-lg bg-emerald-900 px-4 py-3 text-sm text-white disabled:opacity-60">View authentication audit</button>
        {audit && <><ul className="mt-4 space-y-3 text-sm">{audit.items.map((item) => <li key={item.id} className="rounded-lg bg-stone-50 p-3"><span className="break-all">{item.action}</span> · {new Date(item.created_at).toLocaleString()}</li>)}</ul>
          {audit.items.length === 0 && <p className="mt-4 text-sm">No authentication events on this page.</p>}
          <div className="mt-4 flex gap-4 text-sm"><button disabled={busy || audit.page <= 1} onClick={() => void loadAudit(audit.page - 1)} className="underline disabled:opacity-40">Previous</button><button disabled={busy || audit.items.length < audit.page_size} onClick={() => void loadAudit(audit.page + 1)} className="underline disabled:opacity-40">Next</button></div>
        </>}
      </div>}
    </>}
    <Link href="/account" className="mt-6 inline-block text-sm text-emerald-900 underline">Back to account</Link>
  </>;
}
