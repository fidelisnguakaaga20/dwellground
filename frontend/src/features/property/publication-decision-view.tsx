"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { AccountError, accountMutation } from "@/lib/auth-api";
import { type PublicationReason, reasonText } from "@/features/property/publication-status";

type SuspendReason = "report_under_review" | "evidence_concern" | "policy_breach";
type Review = { property_id: string; state: "not_approved" | "published" | "not_published" | "suspended";
  reasons: PublicationReason[]; approved_at: string | null; suspend_reason: SuspendReason | null; server_time: string;
  version: number; review_version: number | null; context_digest: string | null;
  approval_blockers: PublicationReason[]; can_approve: boolean; can_suspend: boolean };
const states = { not_approved: "Not approved", published: "Published", not_published: "Approved but not currently eligible", suspended: "Suspended" };
const suspensions: Record<SuspendReason, string> = { report_under_review: "Report under review", evidence_concern: "Evidence concern", policy_breach: "Policy breach" };

export function PublicationDecisionView({ propertyId }: { propertyId: string }) {
  const [review, setReview] = useState<Review | null>(null);
  const [reason, setReason] = useState<SuspendReason | "">("");
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const generation = useRef(0);
  const path = `publication-decisions/${encodeURIComponent(propertyId)}`;
  const clear = useCallback(() => { generation.current++; setReview(null); setNotice(""); }, []);
  const load = useCallback(async (signal?: AbortSignal) => {
    const current = ++generation.current;
    setBusy(true); setReview(null);
    try {
      const response = await fetch(`/api/v1/auth/${path}`, { cache: "no-store", credentials: "same-origin", signal });
      const body = await response.json();
      if (!response.ok) throw new AccountError(response.status, body.detail ?? "Publication decisions are unavailable.");
      if (signal?.aborted || current !== generation.current) return;
      setReview(body as Review); setError("");
    } catch (failure) {
      if (signal?.aborted || current !== generation.current) return;
      if (failure instanceof AccountError && failure.status === 401) window.location.replace("/login");
      setError(failure instanceof Error ? failure.message : "Publication decisions are unavailable. Reload before continuing.");
    } finally { if (!signal?.aborted && current === generation.current) setBusy(false); }
  }, [path]);
  useEffect(() => {
    const controller = new AbortController();
    const refresh = () => { if (!document.hidden) void load(controller.signal); };
    refresh(); window.addEventListener("focus", refresh); window.addEventListener("pagehide", clear);
    return () => { controller.abort(); clear(); window.removeEventListener("focus", refresh); window.removeEventListener("pagehide", clear); };
  }, [clear, load]);
  async function decide(decision: "approve" | "suspend") {
    if (!review || busy) return;
    if (decision === "suspend" && !reason) { setError("Choose a reason before suspending."); return; }
    const current = ++generation.current; setBusy(true); setError(""); setNotice("");
    const body = decision === "approve"
      ? { expected_version: review.version, decision, expected_review_version: review.review_version, expected_context: review.context_digest }
      : { expected_version: review.version, decision, suspend_reason: reason };
    try {
      const result = await accountMutation<Review>(`${path}/decide`, body);
      if (generation.current !== current) return;
      setReview(result); setReason("");
      setNotice(decision === "approve" ? "Approved this exact version." : "Listing suspended.");
    } catch (failure) {
      if (generation.current !== current) return;
      setReview(null);
      if (failure instanceof AccountError && failure.status === 401) window.location.replace("/login");
      setError(`${failure instanceof Error ? failure.message : "The result is uncertain."} Reload to check whether the decision was recorded.`);
    } finally { if (generation.current === current) setBusy(false); }
  }
  const button = "rounded-lg border border-stone-300 px-4 py-3 text-sm disabled:opacity-50";
  return <div className="min-w-0 break-words">
    <h1 className="text-2xl font-semibold">Publication decision</h1>
    <p className="mt-4 rounded-lg bg-amber-50 p-4 text-sm">Generated test listings only. Approval covers this exact version; any later edit, expired check or stale availability removes it from publication automatically.</p>
    {error && <p role="alert" className="mt-4 text-sm text-red-900">{error}</p>}
    {notice && <p role="status" className="mt-4 text-sm text-emerald-900">{notice}</p>}
    <button className={`${button} mt-5`} disabled={busy} onClick={() => void load()}>Reload</button>
    {!review ? <p role="status" className="mt-5">{busy ? "Loading…" : "Reload before continuing."}</p> : <div className="mt-5 space-y-4 text-sm">
      <p data-testid="publication-state" className="font-medium">{states[review.state]}{review.suspend_reason ? ` · ${suspensions[review.suspend_reason]}` : ""}</p>
      {review.state !== "published" && review.reasons.length > 0 && <ul className="list-disc space-y-1 pl-5">{review.reasons.map(item => <li key={item}>{reasonText[item]}</li>)}</ul>}
      <section aria-label="Approval" className="space-y-2 rounded-lg border border-stone-200 p-4">
        <h2 className="font-semibold">Approve the submitted version</h2>
        {review.approval_blockers.length > 0
          ? <ul className="list-disc space-y-1 pl-5">{review.approval_blockers.map(item => <li key={item}>{reasonText[item]}</li>)}</ul>
          : <p>All publication prerequisites are met.</p>}
        <button className={button} disabled={busy || !review.can_approve} onClick={() => void decide("approve")}>Approve for publication</button>
      </section>
      {review.can_suspend && <section aria-label="Suspension" className="flex flex-wrap items-end gap-3 rounded-lg border border-stone-200 p-4">
        <label className="block">Reason to suspend<select aria-label="Reason to suspend" className="mt-1 block rounded-lg border border-stone-300 bg-white p-2" value={reason} onChange={event => setReason(event.target.value as SuspendReason)}><option value="">Choose a reason</option>{Object.entries(suspensions).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></label>
        <button className={button} disabled={busy} onClick={() => void decide("suspend")}>Suspend listing</button>
      </section>}
    </div>}
    <Link href="/account/verification-assignments" className="mt-8 inline-block text-sm text-emerald-900 underline">Back to assignments</Link>
  </div>;
}
