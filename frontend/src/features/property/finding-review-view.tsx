"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { AccountError, accountMutation } from "@/lib/auth-api";

type Category = "identity" | "letting_authority" | "photo_location" | "property_visit";
type ReturnReason = "source_unclear" | "wrong_source" | "outcome_unsupported" | "new_visit_needed";
type Item = { category: Category; version: number; state: string; effective_state: string;
  outcome: string | null; reason: string | null; observed_at: string | null; expires_at: string | null;
  review_result: "unreviewed" | "accepted" | "returned"; return_reason: ReturnReason | null;
  check_passed: boolean; check_failed: boolean; source_read_required: boolean; source_read: boolean;
  can_accept: boolean; can_return: boolean };
type Review = { property_id: string; assignment_version: number; review_version: number;
  context_digest: string; server_time: string; deadline: string; items: Item[] };
const labels: Record<Category, string> = { identity: "Identity", letting_authority: "Authority to let this property", photo_location: "Photo and location consistency", property_visit: "Independent property visit" };
const outcomes: Record<string, string> = { not_established: "Not established", supports_review: "Supports further review", inconsistent: "Evidence conflict" };
const reasons: Record<ReturnReason, string> = { source_unclear: "Source unclear", wrong_source: "Wrong source", outcome_unsupported: "Outcome not supported", new_visit_needed: "New visit needed" };
const results = { unreviewed: "Not yet reviewed", accepted: "Accepted", returned: "Returned for correction" };

export function FindingReviewView({ propertyId }: { propertyId: string }) {
  const [review, setReview] = useState<Review | null>(null);
  const [reason, setReason] = useState<Record<string, ReturnReason | "">>({});
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const generation = useRef(0);
  const path = `finding-reviews/${encodeURIComponent(propertyId)}`;
  const clear = useCallback(() => { generation.current++; setReview(null); setReason({}); setNotice(""); }, []);
  const load = useCallback(async (signal?: AbortSignal) => {
    const current = ++generation.current;
    setBusy(true); setReview(null); setReason({});
    try {
      const response = await fetch(`/api/v1/auth/${path}`, { cache: "no-store", credentials: "same-origin", signal });
      const body = await response.json();
      if (!response.ok) throw new AccountError(response.status, body.detail ?? "Finding review is unavailable.");
      if (signal?.aborted || current !== generation.current) return;
      setReview(body as Review); setError("");
    } catch (failure) {
      if (signal?.aborted || current !== generation.current) return;
      if (failure instanceof AccountError && failure.status === 401) window.location.replace("/login");
      setError(failure instanceof Error ? failure.message : "Finding review is unavailable. Reload before continuing.");
    } finally { if (!signal?.aborted && current === generation.current) setBusy(false); }
  }, [path]);
  useEffect(() => {
    const controller = new AbortController();
    const refresh = () => { if (!document.hidden) void load(controller.signal); };
    refresh(); window.addEventListener("focus", refresh); window.addEventListener("pagehide", clear);
    return () => { controller.abort(); clear(); window.removeEventListener("focus", refresh); window.removeEventListener("pagehide", clear); };
  }, [clear, load]);
  async function decide(item: Item, decision: "accept" | "return") {
    if (!review || busy) return;
    const chosen = reason[item.category];
    if (decision === "return" && !chosen) { setError("Choose a reason before returning this finding."); return; }
    const current = ++generation.current; setBusy(true); setError(""); setNotice("");
    try {
      const result = await accountMutation<Review>(`${path}/${item.category}/decide`, {
        expected_version: item.version, expected_assignment_version: review.assignment_version,
        expected_review_version: review.review_version, expected_context: review.context_digest,
        decision, return_reason: decision === "return" ? chosen : null });
      if (generation.current !== current) return;
      setReview(result); setReason({});
      setNotice(decision === "accept" ? "Finding accepted. The listing is still not published." : "Finding returned. The verifier can record a fresh observation.");
    } catch (failure) {
      if (generation.current !== current) return;
      setReview(null);
      if (failure instanceof AccountError && failure.status === 401) window.location.replace("/login");
      setError(`${failure instanceof Error ? failure.message : "The result is uncertain."} Reload to check whether the decision was recorded.`);
    } finally { if (generation.current === current) setBusy(false); }
  }
  const button = "rounded-lg border border-stone-300 px-4 py-3 text-sm disabled:opacity-50";
  const date = (value: string) => new Date(value).toLocaleString("en-NG", { timeZoneName: "short" });
  return <div className="min-w-0 break-words">
    <h1 className="text-2xl font-semibold">Review verifier findings</h1>
    <p className="mt-4 rounded-lg bg-amber-50 p-4 text-sm">Generated test observations only. Accepting a finding does not publish the listing.</p>
    <p className="mt-4 text-sm">Before accepting a positive or conflicting finding, open the same source yourself in the image or visit-photo viewer during this session.</p>
    {error && <p role="alert" className="mt-4 text-sm text-red-900">{error}</p>}
    {notice && <p role="status" className="mt-4 text-sm text-emerald-900">{notice}</p>}
    <div className="mt-5 flex flex-wrap gap-4 text-sm">
      <button className={button} disabled={busy} onClick={() => void load()}>Reload findings</button>
      <Link href={`/account/evidence-review/${encodeURIComponent(propertyId)}`} target="_blank" rel="noopener noreferrer" className="self-center text-emerald-900 underline">Open image viewer</Link>
      <Link href={`/account/visit-photo-review/${encodeURIComponent(propertyId)}`} target="_blank" rel="noopener noreferrer" className="self-center text-emerald-900 underline">Open visit-photo viewer</Link>
    </div>
    {!review ? <p role="status" className="mt-5">{busy ? "Loading findings…" : "Reload before continuing."}</p> : review.items.map(item => (
      <section key={item.category} aria-label={labels[item.category]} className="mt-5 space-y-2 rounded-lg border border-stone-200 p-4 text-sm">
        <h2 className="font-semibold">{labels[item.category]}</h2>
        <p data-testid={`review-${item.category}`}>{item.effective_state.replaceAll("_", " ")} · {results[item.review_result]}{item.return_reason ? ` · ${reasons[item.return_reason]}` : ""}{item.check_passed ? " · Check passed" : item.check_failed ? " · Check failed" : ""}</p>
        {item.outcome && <p>Observation: {outcomes[item.outcome]}</p>}
        {item.observed_at && <p>Observed: <time dateTime={item.observed_at}>{date(item.observed_at)}</time></p>}
        {item.source_read_required && item.can_return && <p>{item.source_read ? "You reviewed this source in this session." : "Review this source yourself before accepting."}</p>}
        {(item.can_accept || item.can_return) && <div className="flex flex-wrap items-end gap-3">
          <button className={button} disabled={busy || !item.can_accept} onClick={() => void decide(item, "accept")}>Accept finding</button>
          <label className="block">Reason to return<select aria-label={`Reason to return ${labels[item.category]}`} className="mt-1 block rounded-lg border border-stone-300 bg-white p-2" value={reason[item.category] ?? ""} onChange={event => setReason(values => ({ ...values, [item.category]: event.target.value as ReturnReason }))}><option value="">Choose a reason</option>{Object.entries(reasons).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></label>
          <button className={button} disabled={busy || !item.can_return} onClick={() => void decide(item, "return")}>Return for correction</button>
        </div>}
      </section>
    ))}
    <Link href="/account/verification-assignments" className="mt-8 inline-block text-sm text-emerald-900 underline">Back to assignments</Link>
  </div>;
}
