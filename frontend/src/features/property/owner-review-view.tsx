"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { AccountError, propertyMutation, propertyQuery } from "@/lib/auth-api";

type Check = { key: string; label: string; status: "complete" | "missing" | "pending" | "blocked"; issues: string[] };
type Review = {
  version: number; state: "draft" | "submitted" | "rejected" | "archived"; effective_state: "draft" | "submitted" | "rejected" | "archived" | "changes_requested";
  reason: "not_submitted" | "current" | "changed" | "not_ready" | "withdrawn" | "archived" | "changes_requested" | "rejected";
  rejection: { source_version: number; decision_version: number; is_current_request: boolean; created_at: string; reason: { code: string; label: string; guidance: string } } | null;
  change_request: { review_version: number; is_latest_request: boolean; created_at: string; reasons: { code: string; label: string; guidance: string }[] } | null;
  context_digest: string; ready_for_submission: boolean; can_submit: boolean; can_withdraw: boolean;
  publication_eligible: false; submission_checks: Check[]; publication_checks: Check[];
  submitted_at: string | null; server_time: string; availability_expires_at: string | null;
};
const labels = { complete: "Complete", missing: "Needs information", pending: "Pending", blocked: "Not configured" };
function Checklist({ title, items }: { title: string; items: Check[] }) {
  return <section aria-label={title} className="mt-7">
    <h2 className="text-xl font-semibold">{title}</h2>
    <ul className="mt-4 space-y-3">{items.map((item) => <li key={item.key} className="min-w-0 rounded-lg border border-stone-200 p-4 text-sm">
      <p className="font-medium">{item.label}</p><p className="mt-1 text-stone-600">{labels[item.status]}</p>
      {item.issues.length > 0 && <ul className="mt-3 list-disc space-y-2 break-words pl-5">{item.issues.map((issue, index) => <li key={index}>{issue}</li>)}</ul>}
    </li>)}</ul>
  </section>;
}

export function OwnerReviewView({ propertyId }: { propertyId: string }) {
  const [data, setData] = useState<Review | null>(null);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [deadlinePassed, setDeadlinePassed] = useState(false);
  const generation = useRef(0);
  const path = `/${encodeURIComponent(propertyId)}/review`;
  const invalidate = useCallback(() => { generation.current++; }, []);
  const clear = useCallback(() => { invalidate(); setData(null); setNotice(""); setDeadlinePassed(false); }, [invalidate]);
  const load = useCallback(async (signal?: AbortSignal) => {
    const current = ++generation.current;
    setBusy(true); setNotice("");
    try {
      const result = await propertyQuery<Review>(path, signal);
      if (signal?.aborted || current !== generation.current) return;
      setData(result); setDeadlinePassed(false); setError("");
    } catch (failure) {
      if (signal?.aborted || current !== generation.current) return;
      setData(null);
      if (failure instanceof AccountError && failure.status === 401) window.location.replace("/login");
      setError(failure instanceof Error ? failure.message : "Unable to load the review checklist. Reload to try again.");
    } finally { if (!signal?.aborted && current === generation.current) setBusy(false); }
  }, [path]);

  useEffect(() => {
    const controller = new AbortController();
    const refresh = () => { void load(controller.signal); };
    refresh();
    window.addEventListener("focus", refresh); window.addEventListener("pageshow", refresh); window.addEventListener("pagehide", clear);
    return () => { controller.abort(); invalidate(); window.removeEventListener("focus", refresh); window.removeEventListener("pageshow", refresh); window.removeEventListener("pagehide", clear); };
  }, [clear, invalidate, load]);
  useEffect(() => {
    if (!data?.ready_for_submission || !data.availability_expires_at) return;
    const remaining = Math.max(0, Date.parse(data.availability_expires_at) - Date.parse(data.server_time));
    const timer = window.setTimeout(() => { setDeadlinePassed(true); void load(); }, Math.min(remaining, 2_147_483_647));
    return () => window.clearTimeout(timer);
  }, [data, load]);

  async function act(action: "submit" | "withdraw") {
    if (!data || busy || deadlinePassed) return;
    const current = ++generation.current;
    setBusy(true); setError(""); setNotice("");
    try {
      const result = await propertyMutation<Review>(`${path}/${action}`, { expected_version: data.version, expected_context: data.context_digest });
      if (current !== generation.current) return;
      setData(result); setDeadlinePassed(false);
      setNotice(action === "submit" ? "Preliminary request recorded. No review decision has been made." : "Review request withdrawn. The private draft is retained.");
    } catch (failure) {
      if (current !== generation.current) return;
      setData(null);
      setError(failure instanceof Error ? failure.message : "Unable to save. Reload to check the actual outcome before trying again.");
    } finally { if (current === generation.current) setBusy(false); }
  }

  const status = deadlinePassed && data?.effective_state === "submitted" ? "draft" : data?.effective_state;
  return <>
    <h1 className="text-2xl font-semibold">Review checklist</h1>
    <p className="mt-4 text-sm leading-relaxed">Prepare your private rental draft for preliminary review. Submission records the current version; it does not verify the property, approve it or publish it.</p>
    <p className="mt-4 rounded-lg bg-amber-50 p-4 text-sm font-medium text-amber-950">Not published. Verification and administrator approval are still required.</p>
    {error && <p role="alert" className="mt-4 text-sm text-red-900">{error}</p>}
    {notice && <p role="status" className="mt-4 text-sm text-emerald-900">{notice}</p>}
    <button disabled={busy} onClick={() => void load()} className="mt-5 text-sm text-emerald-900 underline disabled:opacity-50">Reload review checklist</button>
    {!data ? <p role="status" className="mt-5">{busy ? "Loading review checklist…" : "Checklist unavailable. Reload before trying again."}</p> : <>
      <section aria-label="Current review request" className="mt-6 space-y-3 rounded-lg bg-stone-50 p-4 text-sm">
        <p>Request status: <strong data-testid="review-status">{status === "submitted" ? "Submitted for preliminary review" : status === "rejected" ? "Preliminary request rejected" : status === "archived" ? "Archived" : status === "changes_requested" ? "Changes requested" : "Draft"}</strong></p>
        {data.reason === "changes_requested" && <p>Check the requested items below, then explicitly submit a new request. Resubmission does not establish approval or prove that corrections were made.</p>}
        {data.reason === "not_submitted" && <p>No review request has been submitted.</p>}
        {data.reason === "changed" && <p>The submitted context changed. Check the current details and submit a new version.</p>}
        {(data.reason === "not_ready" || deadlinePassed) && <p>The submission requirements are no longer met. Check the availability deadline and missing details.</p>}
        {data.reason === "withdrawn" && <p>You withdrew the last request. You can submit again after checking the current details.</p>}
        {data.reason === "archived" && <p>This property is archived. Review requests are read-only.</p>}
        {data.submitted_at && <p>Last submitted: <time dateTime={data.submitted_at}>{new Date(data.submitted_at).toLocaleString("en-NG", { timeZoneName: "short" })}</time> · Review version {data.version}</p>}
      </section>
      {data.rejection && <section aria-label="Recorded preliminary rejection" className="mt-6 rounded-lg border border-red-200 p-4 text-sm">
        <h2 className="font-semibold">Rejection of submission {data.rejection.source_version}</h2>
        <p className="mt-2">{data.rejection.is_current_request ? "Decision on this request." : "Historical decision on an earlier request."} Recorded {new Date(data.rejection.created_at).toLocaleString("en-NG")}.</p>
        <p className="mt-3 font-medium">{data.rejection.reason.label}</p><p className="mt-2">{data.rejection.reason.guidance}</p>
        <p className="mt-2">Your private draft is retained. A new submission requires the current checklist to be ready.</p>
      </section>}
      {data.change_request && <section aria-label="Requested owner corrections" className="mt-6 rounded-lg border border-amber-200 p-4 text-sm">
        <h2 className="font-semibold">Corrections requested for review version {data.change_request.review_version}</h2>
        {!data.change_request.is_latest_request && <p className="mt-2">Feedback for an earlier review version. It does not establish approval.</p>}
        <ul className="mt-3 space-y-3">{data.change_request.reasons.map((item) => <li key={item.code}><p className="font-medium">{item.label}</p><p className="mt-1">{item.guidance}</p></li>)}</ul>
      </section>}
      <Checklist title="Before preliminary submission" items={data.submission_checks} />
      <div className="mt-6 flex flex-col gap-3 sm:flex-row" aria-busy={busy}>
        {data.can_submit && <button disabled={busy || deadlinePassed} onClick={() => void act("submit")} className="rounded-lg bg-emerald-900 px-4 py-3 text-sm text-white disabled:opacity-50">Submit for preliminary review</button>}
        {data.can_withdraw && <button disabled={busy || deadlinePassed} onClick={() => void act("withdraw")} className="rounded-lg border border-stone-300 px-4 py-3 text-sm disabled:opacity-50">Withdraw review request</button>}
      </div>
      <Checklist title="Still required before publication" items={data.publication_checks} />
    </>}
    <nav aria-label="Property workspace" className="mt-8 flex flex-col gap-4 text-sm text-emerald-900">
      <Link href={`/landlord/properties/${encodeURIComponent(propertyId)}/field-visit`} className="underline">Verification visit appointment</Link>
      <Link href={`/landlord/properties/${encodeURIComponent(propertyId)}/location`} className="underline">Property area</Link>
      <Link href={`/landlord/properties/${encodeURIComponent(propertyId)}/details`} className="underline">Amenities and sharing choices</Link>
      <Link href="/landlord/properties" className="underline">Back to my property drafts</Link>
      <Link href={`/landlord/properties/${encodeURIComponent(propertyId)}/costs`} className="underline">Rental terms and costs</Link>
      <Link href={`/landlord/properties/${encodeURIComponent(propertyId)}/availability`} className="underline">Rental availability</Link>
      <Link href={`/landlord/properties/${encodeURIComponent(propertyId)}/photos`} className="underline">Property photos</Link>
      <Link href="/verify-phone" className="underline">Verify your phone</Link>
    </nav>
  </>;
}
