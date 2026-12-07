"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { AccountError, propertyMutation, propertyQuery } from "@/lib/auth-api";

type Check = { key: string; label: string; status: "complete" | "missing" | "pending" | "blocked"; issues: string[] };
type Status = {
  property_id: string; version: number; state: "not_listed" | "listed" | "unlisted" | "removed"; published: boolean;
  reasons: string[]; checks: Check[]; can_publish: boolean; can_unpublish: boolean; declaration: string;
  listed_at: string | null; removed_reason: string | null; server_time: string;
};

// Inside the guided listing page, each item links to its step there (decision 212).
const STEP_OF: Record<string, number> = { property_details: 1, area: 2, coverage: 2, costs: 3, photos: 4, amenities: 5, availability: 6 };

function fixLink(key: string, propertyId: string, embedded = false) {
  const id = encodeURIComponent(propertyId);
  if (embedded && STEP_OF[key]) return `/landlord/properties/${id}/list?step=${STEP_OF[key]}`;
  const links: Record<string, string> = {
    account: "/account", phone: "/verify-phone", property_details: "/landlord/properties",
    area: `/landlord/properties/${id}/location`, coverage: `/landlord/properties/${id}/location`,
    costs: `/landlord/properties/${id}/costs`, amenities: `/landlord/properties/${id}/details`,
    photos: `/landlord/properties/${id}/photos`, availability: `/landlord/properties/${id}/availability`,
  };
  return links[key];
}

const primary = "rounded-lg bg-emerald-900 px-5 py-3 font-medium text-white hover:bg-emerald-800 focus-visible:outline-2 focus-visible:outline-offset-4 disabled:opacity-50";
const secondary = "rounded-lg border border-stone-300 px-5 py-3 font-medium hover:bg-stone-50 focus-visible:outline-2 focus-visible:outline-offset-4 disabled:opacity-50";

export function OwnerListingView({ propertyId, embedded = false, onChanged }: { propertyId: string; embedded?: boolean; onChanged?: () => void }) {
  const [status, setStatus] = useState<Status | null>(null);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);
  const path = `/${encodeURIComponent(propertyId)}/listing`;

  const load = useCallback(async (signal?: AbortSignal) => {
    setBusy(true);
    try {
      const result = await propertyQuery<Status>(path, signal);
      if (signal?.aborted) return;
      setStatus(result); setError("");
    } catch (failure) {
      if (signal?.aborted) return;
      setStatus(null);
      if (failure instanceof AccountError && failure.status === 401) window.location.replace("/login");
      setError(failure instanceof Error ? failure.message : "Unable to load your listing. Reload to try again.");
    } finally { if (!signal?.aborted) setBusy(false); }
  }, [path]);

  useEffect(() => {
    const controller = new AbortController();
    const refresh = () => { void load(controller.signal); };
    refresh();
    window.addEventListener("focus", refresh);
    return () => { controller.abort(); window.removeEventListener("focus", refresh); };
  }, [load]);

  function openDialog() { setConfirmed(false); setError(""); dialog.current?.showModal(); }
  function closeDialog() { dialog.current?.close(); }

  async function act(action: "publish" | "unpublish") {
    if (!status || busy) return;
    setBusy(true); setError(""); setNotice("");
    try {
      const body = action === "publish" ? { expected_version: status.version, confirmed } : { expected_version: status.version };
      const result = await propertyMutation<Status>(`${path}/${action}`, body);
      setStatus(result); onChanged?.();
      setNotice(action === "publish" ? "Your house is listed. Tenants can see it now." : "Your house is off DWELLGROUND. You can list it again at any time.");
      closeDialog();
    } catch (failure) {
      closeDialog();
      setError(failure instanceof Error ? failure.message : "Unable to save. Reload to check before trying again.");
      void load();
    } finally { setBusy(false); }
  }

  const missing = status?.checks.filter(item => item.status !== "complete") ?? [];
  return <>
    {!embedded && <><h1 className="text-2xl font-semibold">List your house</h1>
    <p className="mt-3 text-sm leading-relaxed text-stone-600">Finish the items below, then list your house. Tenants see it straight away. Your exact address stays private until you agree a viewing.</p></>}
    {error && <p role="alert" className="mt-4 text-sm text-red-900">{error}</p>}
    {notice && <p role="status" className="mt-4 text-sm text-emerald-900">{notice}</p>}
    {!status ? <p role="status" className="mt-6">{busy ? "Loading…" : "Unavailable. Reload to try again."}</p> : <>
      <section aria-label="Listing status" data-testid="listing-status" className={`mt-6 rounded-lg p-4 text-sm ${status.published ? "bg-emerald-50 text-emerald-950" : "bg-amber-50 text-amber-950"}`}>
        {status.published && <p className="font-medium">Listed. Tenants can see your house. Confirm it is still available every 7 days to keep it listed.</p>}
        {status.state === "removed" && <p className="font-medium">DWELLGROUND removed this listing. Contact support if you think this is a mistake.</p>}
        {!status.published && status.state === "listed" && <p className="font-medium">{status.reasons.includes("reports") ? "Hidden while DWELLGROUND looks at reports from tenants." : "Listed, but hidden until the items below are fixed."}</p>}
        {(status.state === "not_listed" || status.state === "unlisted") && <p className="font-medium">Not listed yet.</p>}
      </section>
      {status.state !== "removed" && <section aria-label="Before you list" className="mt-6">
        <h2 className="text-lg font-semibold">{missing.length === 0 ? "Everything is ready" : `${missing.length} thing${missing.length === 1 ? "" : "s"} left to do`}</h2>
        <ul className="mt-3 space-y-2">{status.checks.map(item => <li key={item.key} className="rounded-lg border border-stone-200 p-3 text-sm">
          <p className="font-medium">{item.status === "complete" ? "✓ " : ""}{item.label}</p>
          {item.status !== "complete" && <>
            {item.issues.map((issue, index) => <p key={index} className="mt-1 text-stone-700">{issue}</p>)}
            {fixLink(item.key, propertyId, embedded) && <Link href={fixLink(item.key, propertyId, embedded)} className="mt-1 inline-block text-emerald-900 underline">Fix this</Link>}
          </>}
        </li>)}</ul>
      </section>}
      <div className="mt-6 flex flex-col gap-3 sm:flex-row" aria-busy={busy}>
        {status.can_publish && <button type="button" onClick={openDialog} disabled={busy} className={primary}>List my house</button>}
        {status.can_unpublish && <button type="button" onClick={() => void act("unpublish")} disabled={busy} className={secondary}>Take my house off DWELLGROUND</button>}
      </div>
    </>}
    <dialog ref={dialog} aria-labelledby="declaration-heading" className="m-auto w-[min(32rem,calc(100%-2rem))] rounded-2xl bg-white p-6 text-stone-950 backdrop:bg-stone-950/50">
      <h2 id="declaration-heading" className="text-xl font-semibold">Before you list</h2>
      <p className="mt-3 text-sm leading-relaxed">{status?.declaration}</p>
      <label className="mt-4 flex items-start gap-3 text-sm font-medium">
        <input type="checkbox" checked={confirmed} onChange={event => setConfirmed(event.target.checked)} className="mt-1 h-4 w-4" />
        <span>I confirm</span>
      </label>
      <div className="mt-5 flex flex-col gap-3 sm:flex-row">
        <button type="button" onClick={() => void act("publish")} disabled={!confirmed || busy} className={primary}>List my house now</button>
        <button type="button" onClick={closeDialog} className={secondary}>Cancel</button>
      </div>
    </dialog>
    {!embedded && <nav aria-label="Property workspace" className="mt-8 flex flex-col gap-3 text-sm text-emerald-900">
      <Link href="/landlord/properties" className="underline">Back to my houses</Link>
    </nav>}
  </>;
}
