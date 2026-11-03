"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { AccountError, accountMutation } from "@/lib/auth-api";

type Reference = { property_id: string; version: number; review_version: number };
type Page<T> = { items: T[]; page: number; has_more: boolean };
type Queue = Page<Reference> & { can_assign: boolean };
type Detail = { property_id: string; version: number; state: string; effective_state: string;
  assignee_id: string | null; linked_review_version: number | null; review_version: number;
  context_digest: string; can_assign: boolean; can_cancel: boolean; can_respond: boolean;
  due_at: string | null; server_time: string; availability_expires_at: string | null;
  publication_eligible: false; findings_state: "separate_checklist"; review_result: "not_reviewed" };
const status: Record<string, string> = { unassigned: "Unassigned", assigned: "Awaiting verifier response", accepted: "Accepted — checks not completed", declined: "Declined", cancelled: "Cancelled", stale: "Changed or overdue — action blocked" };
const root = "/api/v1/auth/verification-assignments";
async function query<T>(url: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(url, { credentials: "same-origin", cache: "no-store", signal });
  if (!response.ok) { const body = await response.json().catch(() => ({})); throw new AccountError(response.status, body.detail ?? "Assignment access is unavailable. Reload to check your session."); }
  return response.json() as Promise<T>;
}

export function VerificationAssignmentsView() {
  const [queue, setQueue] = useState<Queue | null>(null);
  const [candidates, setCandidates] = useState<Page<Reference> | null>(null);
  const [verifiers, setVerifiers] = useState<Page<{ id: string }> | null>(null);
  const [detail, setDetail] = useState<Detail | null>(null);
  const [verifier, setVerifier] = useState("");
  const [due, setDue] = useState("");
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(true);
  const [expired, setExpired] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const generation = useRef(0);
  const selection = useRef<string | null>(null);
  const clear = useCallback(() => { generation.current++; setQueue(null); setCandidates(null); setVerifiers(null); setDetail(null); setVerifier(""); setDue(""); setReason(""); setNotice(""); setExpired(false); }, []);
  const load = useCallback(async (id: string | null = selection.current, group = "tasks", page = 1, signal?: AbortSignal) => {
    selection.current = id;
    setSelected(id);
    const current = ++generation.current;
    setBusy(true); setQueue(null); setCandidates(null); setVerifiers(null); setDetail(null); setNotice(""); setVerifier(""); setDue(""); setReason(""); setExpired(false);
    try {
      const tasks = await query<Queue>(`${root}?page=${group === "tasks" ? page : 1}`, signal);
      const [candidatePage, verifierPage, opened] = await Promise.all([
        tasks.can_assign ? query<Page<Reference>>(`/api/v1/auth/admin/listing-reviews?page=${group === "candidates" ? page : 1}`, signal) : Promise.resolve(null),
        tasks.can_assign ? query<Page<{ id: string }>>(`${root}/verifiers?page=${group === "verifiers" ? page : 1}`, signal) : Promise.resolve(null),
        id ? query<Detail>(`${root}/${encodeURIComponent(id)}`, signal) : Promise.resolve(null),
      ]);
      if (signal?.aborted || current !== generation.current) return;
      setQueue(tasks); setCandidates(candidatePage); setVerifiers(verifierPage); setDetail(opened); setError("");
    } catch (failure) {
      if (signal?.aborted || current !== generation.current) return;
      if (failure instanceof AccountError && failure.status === 401) window.location.replace("/login");
      setError(failure instanceof Error ? failure.message : "Assignments could not be loaded. Reload before continuing.");
    } finally { if (!signal?.aborted && current === generation.current) setBusy(false); }
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    const refresh = () => { void load(selection.current, "tasks", 1, controller.signal); };
    const hide = () => { selection.current = null; setSelected(null); clear(); };
    refresh(); window.addEventListener("focus", refresh); window.addEventListener("pageshow", refresh); window.addEventListener("pagehide", hide);
    return () => { controller.abort(); clear(); window.removeEventListener("focus", refresh); window.removeEventListener("pageshow", refresh); window.removeEventListener("pagehide", hide); };
  }, [clear, load]);
  useEffect(() => {
    if (!detail || !["assigned", "accepted"].includes(detail.state)) return;
    const deadlines = [detail.due_at, detail.availability_expires_at].filter((value): value is string => value !== null).map((value) => new Date(value).getTime());
    if (deadlines.length === 0) return;
    const remaining = Math.min(...deadlines) - new Date(detail.server_time).getTime();
    if (remaining <= 0) return;
    const timer = window.setTimeout(() => { setExpired(true); void load(); }, Math.min(remaining, 2_147_000_000));
    return () => window.clearTimeout(timer);
  }, [detail, load]);

  async function act(action: "assign" | "respond" | "cancel", response?: "accepted" | "declined") {
    if (!detail || busy || (expired && action !== "cancel")) return;
    const current = ++generation.current; setBusy(true); setError(""); setNotice("");
    try {
      const payload = { expected_version: detail.version, expected_review_version: detail.review_version, expected_context: detail.context_digest,
        ...(action === "assign" ? { assignee_id: verifier, due_at: new Date(due).toISOString() } : {}),
        ...(action === "respond" ? { action: response, reason: response === "declined" ? reason : null } : {}) };
      const result = await accountMutation<Detail>(`verification-assignments/${encodeURIComponent(detail.property_id)}/${action}`, payload);
      if (current !== generation.current) return;
      setDetail(result); setVerifier(""); setDue(""); setReason(""); setNotice("Assignment action recorded. This does not complete a property check or approve publication.");
    } catch (failure) {
      if (current !== generation.current) return;
      setQueue(null); setCandidates(null); setVerifiers(null); setDetail(null); setVerifier(""); setDue(""); setReason("");
      if (failure instanceof AccountError && failure.status === 401) window.location.replace("/login");
      setError(`${failure instanceof Error ? failure.message : "The action result is uncertain."} Reload current assignment to check whether it was recorded before trying again.`);
    } finally { if (current === generation.current) setBusy(false); }
  }
  const button = "text-sm text-emerald-900 underline disabled:opacity-40";
  const input = "mt-2 block w-full rounded-lg border border-stone-300 bg-white p-3 text-sm";
  function pages(data: Page<unknown>, group: string) {
    return <div className="mt-4 flex gap-4"><button disabled={busy || data.page <= 1} onClick={() => void load(selection.current, group, data.page - 1)} className={button}>Previous {group}</button><button disabled={busy || !data.has_more} onClick={() => void load(selection.current, group, data.page + 1)} className={button}>Next {group}</button></div>;
  }
  return <div className="min-w-0 break-words">
    <h1 className="text-2xl font-semibold">Preliminary verification assignments</h1>
    <p className="mt-4 rounded-lg bg-amber-50 p-4 text-sm">Assignments arrange future work. Acceptance does not establish a visit, passed check or approval. Pilot coverage and check procedures still need approval before actual verification work. Contacts, exact addresses, photographs and evidence are unavailable here.</p>
    {error && <p role="alert" className="mt-4 text-sm text-red-900">{error}</p>}
    {notice && <p role="status" className="mt-4 text-sm text-emerald-900">{notice}</p>}
    <div className="mt-5 flex flex-col items-start gap-4"><button disabled={busy} onClick={() => void load(null)} className={button}>Reload assignments</button>{selected && <button disabled={busy} onClick={() => void load()} className={button}>Reload current assignment</button>}</div>
    {!queue ? <p role="status" className="mt-5">{busy ? "Loading assignments…" : "Assignments unavailable. Reload before continuing."}</p> : <>
      <section aria-label="Assignment references" className="mt-6"><h2 className="font-semibold">{queue.can_assign ? "Assigned work" : "Work assigned to you"}</h2><p className="mt-2 text-sm">Open a reference to check its current status. Queue references may be stale.</p>{queue.items.length === 0 && <p className="mt-3 text-sm">No assignments on this page.</p>}<ul className="mt-4 space-y-3">{queue.items.map((item) => <li key={item.property_id} data-testid={`assignment-${item.property_id}`} className="rounded-lg border border-stone-200 p-3 text-sm"><p className="break-all">Property {item.property_id}</p><p className="mt-2">Assignment version {item.version} · Review {item.review_version}</p><button disabled={busy} onClick={() => void load(item.property_id)} className={`mt-3 ${button}`}>Open assignment</button></li>)}</ul>{pages(queue, "tasks")}</section>
      {candidates && <section aria-label="Submitted candidates" className="mt-7"><h2 className="font-semibold">Submitted candidates</h2><p className="mt-2 text-sm">Submission is a request for review, not verification or approval.</p>{candidates.items.length === 0 && <p className="mt-3 text-sm">No submitted candidates on this page.</p>}<ul className="mt-4 space-y-3">{candidates.items.map((item) => <li key={item.property_id} data-testid={`assignment-candidate-${item.property_id}`} className="rounded-lg border border-stone-200 p-3 text-sm"><p className="break-all">Property {item.property_id}</p><p className="mt-2">Review {item.review_version}</p><button disabled={busy} onClick={() => void load(item.property_id)} className={`mt-3 ${button}`}>Open submitted candidate</button></li>)}</ul>{pages(candidates, "candidates")}</section>}
      {detail && <section aria-label="Current preliminary assignment" className="mt-7 rounded-lg border border-stone-200 p-4 text-sm"><h2 className="font-semibold" data-testid="assignment-status">{status[detail.effective_state]}</h2><p className="mt-3 break-all">Property {detail.property_id}</p><p className="mt-2">Assignment version {detail.version} · Current review {detail.review_version}{detail.linked_review_version !== null && ` · Assigned review ${detail.linked_review_version}`}</p>{detail.assignee_id && <p className="mt-2 break-all">Verifier reference: {detail.assignee_id}</p>}{detail.due_at && <p className="mt-2">Due: <time dateTime={detail.due_at}>{new Date(detail.due_at).toLocaleString("en-NG", { timeZoneName: "short" })}</time></p>}<p className="mt-3">Preparation checklist: confirm capacity, declare conflicts and wait for an approved check procedure. Use the separate findings screen for preliminary observations. No evidence is requested or accessible on this assignment screen. No administrator review result, compensation or payment arrangement is recorded here.</p>
        {detail.can_assign && verifiers && <form className="mt-5" onSubmit={(event) => { event.preventDefault(); void act("assign"); }}><fieldset disabled={busy || expired}><legend className="font-semibold">Assign a separate verifier</legend><label htmlFor="assignment-verifier" className="mt-3 block">Eligible verifier</label><select id="assignment-verifier" required value={verifier} onChange={(event) => setVerifier(event.target.value)} className={input}><option value="">Choose a verifier reference</option>{verifiers.items.map((item) => <option key={item.id} value={item.id}>Verifier {item.id.slice(0, 8)}</option>)}</select>{verifiers.items.length === 0 && <p className="mt-2">No eligible verifiers on this page. A separate active property-verifier account must complete authenticator setup first.</p>}<label htmlFor="assignment-due" className="mt-4 block">Due date and time (your local time)</label><input id="assignment-due" type="datetime-local" required value={due} onChange={(event) => setDue(event.target.value)} className={input} />{detail.availability_expires_at && <p className="mt-2">Choose a future time no later than availability expiry: {new Date(detail.availability_expires_at).toLocaleString("en-NG", { timeZoneName: "short" })}.</p>}<button disabled={!verifier || !due} className="mt-4 rounded-lg bg-emerald-900 px-4 py-3 text-white disabled:opacity-40">Assign preliminary work</button></fieldset>{pages(verifiers, "verifiers")}</form>}
        {detail.can_cancel && <button disabled={busy} onClick={() => void act("cancel")} className={`mt-5 ${button}`}>Cancel assignment</button>}
        {detail.can_respond && <div className="mt-5"><button disabled={busy || expired} onClick={() => void act("respond", "accepted")} className="rounded-lg bg-emerald-900 px-4 py-3 text-white disabled:opacity-40">Accept preliminary work</button><label htmlFor="assignment-reason" className="mt-5 block">Reason to decline</label><select id="assignment-reason" value={reason} disabled={busy || expired} onChange={(event) => setReason(event.target.value)} className={input}><option value="">Choose a reason</option><option value="capacity">Capacity</option><option value="conflict">Conflict</option><option value="scheduling">Scheduling</option></select><button disabled={busy || expired || !reason} onClick={() => void act("respond", "declined")} className={`mt-4 ${button}`}>Decline preliminary work</button></div>}
      </section>}
    </>}
    {detail?.effective_state === "accepted" && <Link href={`/account/evidence-review/${encodeURIComponent(detail.property_id)}`} className="mt-6 block text-emerald-900 underline">Review prepared images</Link>}
    {detail?.effective_state === "accepted" && <Link href={`/account/visit-photo-review/${encodeURIComponent(detail.property_id)}`} className="mt-6 block text-emerald-900 underline">Request temporary visit-photo review</Link>}
    {!queue?.can_assign && detail?.effective_state === "accepted" && <Link href={`/account/field-visits/${encodeURIComponent(detail.property_id)}`} className="mt-6 block text-emerald-900 underline">Verification visit appointment</Link>}
    {queue?.can_assign && detail?.effective_state === "accepted" && <Link href={`/account/finding-reviews/${encodeURIComponent(detail.property_id)}`} className="mt-6 block text-emerald-900 underline">Review verifier findings</Link>}
    {queue?.can_assign && detail && <Link href={`/account/publication-decisions/${encodeURIComponent(detail.property_id)}`} className="mt-6 block text-emerald-900 underline">Publication decision</Link>}
    {detail && ["accepted", "cancelled"].includes(detail.effective_state) && <Link href={`/account/verification-compensation/${encodeURIComponent(detail.property_id)}`} className="mt-6 block text-emerald-900 underline">Compensation</Link>}
    {!queue?.can_assign && detail?.effective_state === "accepted" && <Link href={`/account/verification-findings/${encodeURIComponent(detail.property_id)}`} className="mt-6 block text-emerald-900 underline">Independent verification findings</Link>}
    <Link href="/account/security" className="mt-8 inline-block text-sm text-emerald-900 underline">Account security</Link>
  </div>;
}
