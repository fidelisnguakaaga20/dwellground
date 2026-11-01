"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { AccountError, accountMutation } from "@/lib/auth-api";
import { formatNaira } from "@/lib/money";

type Check = { key: string; label: string; status: string; issues: string[] };
type Reason = { code: string; label: string; guidance: string };
type Candidate = { property_id: string; review_version: number; submitted_at: string };
type Queue = { items: Candidate[]; page: number; has_more: boolean };
type Detail = {
  property_id: string; review_version: number; context_digest: string; effective_state: string;
  can_request_changes: boolean; can_reject: boolean; rejection_reason_options: Reason[]; publication_eligible: false; server_time: string; availability_expires_at: string | null;
  submission_checks: Check[]; publication_checks: Check[]; reason_options: Reason[];
  change_request: { review_version: number; is_latest_request: boolean; created_at: string; reasons: Reason[] } | null;
  facts: { property_type: string | null; bedrooms: number | null; bathrooms: number | null; furnishing: string | null;
    rent_amount_kobo: number | null; rent_period: string | null; upfront_periods: number | null; available_from: string | null;
    costs: { complete: boolean; total_mandatory_move_in_kobo: number | null; required_refundable_deposits_kobo: number | null; optional_upfront_kobo: number | null } | null;
    amenities_and_choices: Record<string, string | boolean | null>;
  };
};
const factLabels: Record<string, string> = { water_supply: "Water supply", electricity_connection: "Electricity connection", parking: "Parking", fenced_compound: "Fenced compound", security_presence: "Security personnel", internet_connection: "Internet connection", share_phone: "Phone sharing choice", share_whatsapp: "WhatsApp sharing choice", share_viewing_address: "Confirmed-viewing address sharing choice" };
const statusLabels: Record<string, string> = { draft: "Context changed or no longer ready", submitted: "Current preliminary request", changes_requested: "Changes requested", archived: "Archived" };
async function query<T>(suffix: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(`/api/v1/auth/admin/listing-reviews${suffix}`, { cache: "no-store", credentials: "same-origin", signal });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new AccountError(response.status, body.detail ?? "Triage access is unavailable. Reload to check your session.");
  }
  return response.json() as Promise<T>;
}
function Checks({ title, items }: { title: string; items: Check[] }) {
  return <section aria-label={title} className="mt-6"><h3 className="font-semibold">{title}</h3><ul className="mt-3 space-y-3 text-sm">{items.map((item) => <li key={item.key} className="rounded-lg border border-stone-200 p-3"><p className="font-medium">{item.label} · {item.status.replaceAll("_", " ")}</p>{item.issues.map((issue) => <p key={issue} className="mt-2 break-words">{issue}</p>)}</li>)}</ul></section>;
}

export function ListingTriageView() {
  const [queue, setQueue] = useState<Queue | null>(null);
  const [detail, setDetail] = useState<Detail | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [reasons, setReasons] = useState<string[]>([]);
  const [rejectionReason, setRejectionReason] = useState("");
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [expired, setExpired] = useState(false);
  const generation = useRef(0);
  const invalidate = useCallback(() => { generation.current++; }, []);
  const clear = useCallback(() => { invalidate(); setQueue(null); setDetail(null); setSelected(null); setReasons([]); setRejectionReason(""); setNotice(""); setExpired(false); }, [invalidate]);
  const fail = useCallback((failure: unknown) => {
    setQueue(null); setDetail(null); setReasons([]); setRejectionReason(""); setNotice("");
    if (failure instanceof AccountError && failure.status === 401) window.location.replace("/login");
    setError(failure instanceof Error ? failure.message : "Unable to load. Reload before continuing.");
  }, []);
  const loadQueue = useCallback(async (page = 1, signal?: AbortSignal) => {
    const current = ++generation.current;
    setBusy(true); setQueue(null); setDetail(null); setSelected(null); setReasons([]); setRejectionReason(""); setNotice("");
    try {
      const result = await query<Queue>(`?page=${page}&page_size=20`, signal);
      if (!signal?.aborted && current === generation.current) { setQueue(result); setError(""); }
    } catch (failure) { if (!signal?.aborted && current === generation.current) fail(failure); }
    finally { if (!signal?.aborted && current === generation.current) setBusy(false); }
  }, [fail]);
  const open = useCallback(async (id: string) => {
    const current = ++generation.current;
    setBusy(true); setSelected(id); setDetail(null); setReasons([]); setRejectionReason(""); setNotice(""); setExpired(false);
    try {
      const result = await query<Detail>(`/${encodeURIComponent(id)}`);
      if (current === generation.current) { setDetail(result); setError(""); }
    } catch (failure) { if (current === generation.current) fail(failure); }
    finally { if (current === generation.current) setBusy(false); }
  }, [fail]);
  useEffect(() => {
    const controller = new AbortController();
    const refresh = () => { void loadQueue(1, controller.signal); };
    refresh(); window.addEventListener("focus", refresh); window.addEventListener("pageshow", refresh); window.addEventListener("pagehide", clear);
    return () => { controller.abort(); invalidate(); window.removeEventListener("focus", refresh); window.removeEventListener("pageshow", refresh); window.removeEventListener("pagehide", clear); };
  }, [clear, invalidate, loadQueue]);
  useEffect(() => {
    if (!detail?.can_request_changes || !detail.availability_expires_at) return;
    const remaining = Math.max(0, Date.parse(detail.availability_expires_at) - Date.parse(detail.server_time));
    const timer = window.setTimeout(() => { setExpired(true); void open(detail.property_id); }, Math.min(remaining, 2_147_483_647));
    return () => window.clearTimeout(timer);
  }, [detail, open]);

  async function requestChanges(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!detail?.can_request_changes || busy || expired || !reasons.length) return;
    const current = ++generation.current;
    setBusy(true); setError(""); setNotice("");
    try {
      const result = await accountMutation<Detail>(`admin/listing-reviews/${encodeURIComponent(detail.property_id)}/request-changes`, { expected_version: detail.review_version, expected_context: detail.context_digest, reasons });
      if (current !== generation.current) return;
      setDetail(result); setReasons([]); setRejectionReason(""); setNotice("Correction request recorded. The owner must explicitly submit a new request. Nothing was approved or published.");
      setQueue((previous) => previous ? { ...previous, items: previous.items.filter((item) => item.property_id !== result.property_id) } : null);
    } catch (failure) { if (current === generation.current) {
      fail(failure);
      setError(`${failure instanceof Error ? failure.message : "Unable to record corrections."} Reload current checks to find out whether the request was recorded before trying again.`);
    } }
    finally { if (current === generation.current) setBusy(false); }
  }

  async function rejectRequest(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!detail?.can_reject || busy || expired || !rejectionReason) return;
    const current = ++generation.current;
    setBusy(true); setError(""); setNotice("");
    try {
      await accountMutation(`admin/listing-reviews/${encodeURIComponent(detail.property_id)}/reject`, { expected_version: detail.review_version, expected_context: detail.context_digest, reason: rejectionReason });
      if (current !== generation.current) return;
      setQueue((previous) => previous ? { ...previous, items: previous.items.filter((item) => item.property_id !== detail.property_id) } : null);
      setDetail(null); setSelected(null); setReasons([]); setRejectionReason("");
      setNotice("Preliminary request rejected. The owner can read the reason and submit a new request. Active assignments were cancelled.");
    } catch (failure) {
      if (current !== generation.current) return;
      fail(failure); setRejectionReason("");
      setError(`${failure instanceof Error ? failure.message : "Unable to record rejection."} Reload the candidate queue and owner checklist to check the actual outcome before trying again.`);
    } finally { if (current === generation.current) setBusy(false); }
  }

  return <>
    <h1 className="text-2xl font-semibold">Preliminary listing triage</h1>
    <p className="mt-4 text-sm leading-relaxed">Check structured listing facts, request owner corrections, or reject a preliminary request for an operational reason. Verification and publication require later checks.</p>
    <p className="mt-4 rounded-lg bg-amber-50 p-4 text-sm">The queue contains submission candidates. Open a candidate to check its current version and freshness. Private text, exact addresses, contact values, photographs and identity/authority evidence are not shown here.</p>
    {error && <p role="alert" className="mt-4 text-sm text-red-900">{error}</p>}
    {notice && <p role="status" className="mt-4 text-sm text-emerald-900">{notice}</p>}
    <button disabled={busy} onClick={() => void loadQueue()} className="mt-5 text-sm text-emerald-900 underline disabled:opacity-50">Reload candidate queue</button>
    {!queue ? <p className="mt-4 text-sm">{busy ? "Loading…" : "Candidate list unavailable. Reload the queue."}</p> : <section aria-label="Review candidates" className="mt-5">
      {queue.items.length === 0 && <p className="text-sm">No candidates on this page.</p>}
      <ul className="space-y-3">{queue.items.map((item) => <li key={item.property_id} data-testid={`candidate-${item.property_id}`} className="min-w-0 rounded-lg border border-stone-200 p-4 text-sm">
        <p className="break-all">Property reference: {item.property_id}</p><p className="mt-2">Request version {item.review_version} · {new Date(item.submitted_at).toLocaleString("en-NG")}</p>
        <button disabled={busy} onClick={() => void open(item.property_id)} className="mt-3 text-emerald-900 underline disabled:opacity-50">Open current checks</button>
      </li>)}</ul>
      <div className="mt-4 flex gap-5 text-sm"><button disabled={busy || queue.page <= 1} onClick={() => void loadQueue(queue.page - 1)} className="underline disabled:opacity-50">Previous candidates</button><button disabled={busy || !queue.has_more} onClick={() => void loadQueue(queue.page + 1)} className="underline disabled:opacity-50">Next candidates</button></div>
    </section>}
    {selected && <button disabled={busy} onClick={() => void open(selected)} className="mt-6 text-sm text-emerald-900 underline disabled:opacity-50">Reload current checks</button>}
    {detail && <section aria-label="Current candidate" className="mt-6 min-w-0">
      <h2 className="text-xl font-semibold">Current candidate</h2><p className="mt-3 break-all text-sm">Property reference: {detail.property_id} · Request {detail.review_version}</p>
      <p className="mt-3 font-medium" data-testid="triage-status">{expired ? "Availability expired" : statusLabels[detail.effective_state]}</p>
      <section aria-label="Structured listing facts" className="mt-5 space-y-2 rounded-lg bg-stone-50 p-4 text-sm">
        <p>Property type: {detail.facts.property_type?.replaceAll("_", " ") ?? "Unknown"}</p><p>Bedrooms: {detail.facts.bedrooms ?? "Unknown"} · Bathrooms: {detail.facts.bathrooms ?? "Unknown"}</p>
        <p>Furnishing: {detail.facts.furnishing?.replaceAll("_", " ") ?? "Unknown"}</p>
        <p>Rent: NGN {formatNaira(detail.facts.rent_amount_kobo)} · {detail.facts.rent_period ?? "Unknown period"}</p><p>Upfront periods: {detail.facts.upfront_periods ?? "Unknown"}</p><p>Available from: {detail.facts.available_from ?? "Unknown"}</p>
        <p>Mandatory move-in cash: NGN {formatNaira(detail.facts.costs?.total_mandatory_move_in_kobo ?? null)}</p>
        <p>Refundable deposits included: NGN {formatNaira(detail.facts.costs?.required_refundable_deposits_kobo ?? null)}</p><p>Optional upfront charges excluded: NGN {formatNaira(detail.facts.costs?.optional_upfront_kobo ?? null)}</p>
        {Object.entries(factLabels).map(([key, label]) => { const value = detail.facts.amenities_and_choices[key]; return <p key={key}>{label}: {value === null ? "Not decided" : value === true ? "Yes" : value === false ? "No" : value}</p>; })}
      </section>
      <Checks title="Submission checks" items={detail.submission_checks} /><Checks title="Publication prerequisites" items={detail.publication_checks} />
      {detail.change_request && <section aria-label="Recorded correction request" className="mt-6 rounded-lg bg-stone-50 p-4 text-sm"><p className="font-medium">Correction request for version {detail.change_request.review_version}{detail.change_request.is_latest_request ? "" : " (earlier request)"}</p><ul className="mt-3 space-y-2">{detail.change_request.reasons.map((item) => <li key={item.code}>{item.label}: {item.guidance}</li>)}</ul></section>}
      {detail.can_request_changes && !expired && <form onSubmit={(event) => void requestChanges(event)} className="mt-6"><fieldset disabled={busy} className="space-y-4"><legend className="mb-3 font-semibold">Ask the owner to check</legend>
        {detail.reason_options.map((item) => <label key={item.code} className="flex items-start gap-3 text-sm"><input type="checkbox" checked={reasons.includes(item.code)} onChange={(event) => setReasons((previous) => event.target.checked ? [...previous, item.code] : previous.filter((code) => code !== item.code))} className="mt-1 size-5 shrink-0 accent-emerald-900" /><span>{item.label}</span></label>)}
        <button disabled={!reasons.length || busy} className="rounded-lg bg-emerald-900 px-4 py-3 text-sm text-white disabled:opacity-50">Request owner corrections</button>
      </fieldset></form>}
      {detail.can_reject && !expired && <form key={`${detail.property_id}-${detail.review_version}`} onSubmit={(event) => void rejectRequest(event)} className="mt-8 rounded-lg border border-stone-200 p-4"><fieldset disabled={busy}><legend className="font-semibold">Reject preliminary request</legend>
        <p className="mt-3 text-sm">This closes this submission and cancels active assignments. The private draft is retained; the owner may explicitly submit again.</p>
        <label htmlFor="rejection-reason" className="mt-4 block text-sm">Operational reason</label><select id="rejection-reason" required value={rejectionReason} onChange={(event) => setRejectionReason(event.target.value)} className="mt-2 w-full min-w-0 rounded-lg border border-stone-300 p-3"><option value="">Choose a reason</option>{detail.rejection_reason_options.map((item) => <option key={item.code} value={item.code}>{item.label}</option>)}</select>
        <button disabled={busy || !rejectionReason} className="mt-4 rounded-lg bg-red-900 px-4 py-3 text-sm text-white disabled:opacity-50">Reject this preliminary request</button>
      </fieldset></form>}
    </section>}
    <Link href="/account/security" className="mt-8 inline-block text-sm text-emerald-900 underline">Back to security</Link>
  </>;
}
