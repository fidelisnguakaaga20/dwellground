"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { AccountError, accountMutation } from "@/lib/auth-api";

type Category = "identity" | "letting_authority" | "photo_location" | "property_visit";
type Outcome = "not_established" | "supports_review" | "inconsistent";
type Item = { category: Category; version: number; state: string; effective_state: string;
  outcome: Outcome | null; reason: string | null; resource_id: string | null;
  observed_at: string | null; expires_at: string | null; choices: { id: string; page: number }[];
  can_save: boolean; can_submit: boolean; can_withdraw: boolean;
  review_result: "unreviewed" | "accepted" | "returned"; return_reason: string | null;
  check_passed: boolean; check_failed: boolean };
type Checklist = { property_id: string; assignment_version: number; review_version: number;
  context_digest: string; server_time: string; deadline: string; items: Item[] };
const labels: Record<Category, string> = { identity: "Identity", letting_authority: "Authority to let this property", photo_location: "Photo and location consistency", property_visit: "Independent property visit" };
const outcomes: Record<Outcome, string> = { not_established: "Not established", supports_review: "Supports further review", inconsistent: "Evidence conflict" };
const results = { unreviewed: "Unreviewed", accepted: "Accepted by administrator", returned: "Returned for correction" };
const returns: Record<string, string> = { source_unclear: "source unclear", wrong_source: "wrong source", outcome_unsupported: "outcome not supported", new_visit_needed: "new visit needed" };

export function VerificationFindingsView({ propertyId }: { propertyId: string }) {
  const [checklist, setChecklist] = useState<Checklist | null>(null);
  const [category, setCategory] = useState<Category>("identity");
  const [outcome, setOutcome] = useState<Outcome>("not_established");
  const [reason, setReason] = useState("evidence_missing");
  const [resource, setResource] = useState("");
  const [attested, setAttested] = useState(false);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const generation = useRef(0);
  const path = `verification-findings/${encodeURIComponent(propertyId)}`;
  const reset = useCallback(() => { setOutcome("not_established"); setReason("evidence_missing"); setResource(""); setAttested(false); }, []);
  const clear = useCallback(() => { generation.current++; setChecklist(null); reset(); setNotice(""); }, [reset]);
  const load = useCallback(async (signal?: AbortSignal) => {
    const current = ++generation.current;
    setBusy(true); setChecklist(null); reset(); setNotice("");
    try {
      const response = await fetch(`/api/v1/auth/${path}`, { cache: "no-store", credentials: "same-origin", signal });
      const body = await response.json();
      if (!response.ok) throw new AccountError(response.status, body.detail ?? "Findings are unavailable.");
      if (signal?.aborted || current !== generation.current) return;
      setChecklist(body as Checklist); setError("");
    } catch (failure) {
      if (signal?.aborted || current !== generation.current) return;
      if (failure instanceof AccountError && failure.status === 401) window.location.replace("/login");
      setError(failure instanceof Error ? failure.message : "Findings are unavailable. Reload before continuing.");
    } finally { if (!signal?.aborted && current === generation.current) setBusy(false); }
  }, [path, reset]);
  useEffect(() => {
    const controller = new AbortController();
    const refresh = () => { if (!document.hidden) void load(controller.signal); };
    const visibility = () => { clear(); if (!document.hidden) refresh(); };
    refresh(); window.addEventListener("focus", refresh); window.addEventListener("pageshow", refresh);
    window.addEventListener("pagehide", clear); document.addEventListener("visibilitychange", visibility);
    return () => { controller.abort(); clear(); window.removeEventListener("focus", refresh); window.removeEventListener("pageshow", refresh); window.removeEventListener("pagehide", clear); document.removeEventListener("visibilitychange", visibility); };
  }, [clear, load]);
  useEffect(() => {
    if (!checklist) return;
    const remaining = new Date(checklist.deadline).getTime() - new Date(checklist.server_time).getTime();
    const timer = window.setTimeout(() => { clear(); void load(); }, Math.min(Math.max(remaining, 1), 2_147_000_000));
    return () => window.clearTimeout(timer);
  }, [checklist, clear, load]);
  const selected = checklist?.items.find(item => item.category === category);
  const visit = category === "property_visit";
  async function act(action: "save" | "submit" | "withdraw") {
    if (!checklist || !selected || busy) return;
    const current = ++generation.current; setBusy(true); setError(""); setNotice("");
    const payload = { expected_version: selected.version, expected_assignment_version: checklist.assignment_version,
      expected_review_version: checklist.review_version, expected_context: checklist.context_digest,
      ...(action === "save" ? { outcome, reason: outcome === "supports_review" ? "review_observation" : outcome === "inconsistent" ? "evidence_conflict" : reason,
        resource_id: outcome === "not_established" ? null : resource, attested: outcome !== "not_established" && attested } : {}) };
    try {
      const result = await accountMutation<Checklist>(`${path}/${category}/${action}`, payload);
      if (generation.current !== current) return;
      setChecklist(result); reset(); setNotice("Finding recorded. Administrator review is still required before a check can pass.");
    } catch (failure) {
      if (generation.current !== current) return;
      setChecklist(null); reset();
      if (failure instanceof AccountError && failure.status === 401) window.location.replace("/login");
      setError(`${failure instanceof Error ? failure.message : "The result is uncertain."} Reload findings to check whether the action was recorded before trying again.`);
    } finally { if (generation.current === current) setBusy(false); }
  }
  const button = "rounded-lg border border-stone-300 px-4 py-3 text-sm disabled:opacity-50";
  const input = "mt-2 block w-full rounded-lg border border-stone-300 bg-white p-3";
  const date = (value: string) => new Date(value).toLocaleString("en-NG", { timeZoneName: "short" });
  return <div className="min-w-0 break-words">
    <h1 className="text-2xl font-semibold">Independent verification findings</h1>
    <p className="mt-4 rounded-lg bg-amber-50 p-4 text-sm">Generated test observations only. Real fieldwork is disabled.</p>
    <p className="mt-4 text-sm">Record each check independently. Phone verification and owner availability keep their existing records. An administrator reviews each submitted finding; no finding publishes a listing.</p>
    {error && <p role="alert" className="mt-4 text-sm text-red-900">{error}</p>}
    {notice && <p role="status" className="mt-4 text-sm text-emerald-900">{notice}</p>}
    <button className={`mt-5 ${button}`} disabled={busy} onClick={() => void load()}>Reload findings</button>
    {!checklist || !selected ? <p role="status" className="mt-5">{busy ? "Loading findings…" : "Reload before continuing."}</p> : <>
      <label className="mt-5 block text-sm">Independent check<select aria-label="Independent check" className={input} value={category} disabled={busy} onChange={event => { setCategory(event.target.value as Category); reset(); setNotice(""); }}>{checklist.items.map(item => <option key={item.category} value={item.category}>{labels[item.category]}</option>)}</select></label>
      <section aria-label="Current finding" className="mt-5 space-y-3 rounded-lg border border-stone-200 p-4 text-sm">
        <h2 className="font-semibold">{labels[category]}</h2>
        <p data-testid="finding-status">{selected.effective_state.replaceAll("_", " ")} · Version {selected.version} · {results[selected.review_result]}{selected.return_reason ? ` (${returns[selected.return_reason]})` : ""}</p>
        {selected.outcome && <p>Observation: {outcomes[selected.outcome]}</p>}
        {selected.observed_at && <p>Observed: <time dateTime={selected.observed_at}>{date(selected.observed_at)}</time></p>}
        {selected.expires_at && <p>Preliminary expiry: <time dateTime={selected.expires_at}>{date(selected.expires_at)}</time>. Current assignment, policy and source deadlines also apply.</p>}
        <p>{selected.check_passed ? "Check passed while this accepted finding stays current." : selected.check_failed ? "Check failed: the administrator accepted an evidence conflict." : "No check passed."} No publication approval.</p>
      </section>
      {selected.can_save && <form className="mt-5" onSubmit={event => { event.preventDefault(); void act("save"); }}><fieldset className="space-y-4 text-sm" disabled={busy}>
        <legend className="font-semibold">Save a fresh preliminary observation</legend>
        <label className="block">Observation<select aria-label="Observation" className={input} value={outcome} onChange={event => { setOutcome(event.target.value as Outcome); setResource(""); setAttested(false); }}><option value="not_established">Not established</option><option value="supports_review">Supports further review</option><option value="inconsistent">Evidence conflict</option></select></label>
        {outcome === "not_established" ? <label className="block">Reason<select aria-label="Reason" className={input} value={reason} onChange={event => setReason(event.target.value)}><option value="evidence_missing">Evidence missing</option><option value="unable_to_review">Unable to review</option>{category === "property_visit" && <option value="visit_pending">Independent visit not evidenced</option>}</select></label> : <>
          <p>{visit ? "Review a current photograph from your consented visit in the visit-photo viewer, then return and reload." : "Review the current prepared image in the authorized viewer, then return and reload."} Your observation requires a recent read in this same signed-in session.</p>
          <a href={`/account/${visit ? "visit-photo-review" : "evidence-review"}/${encodeURIComponent(propertyId)}`} target="_blank" rel="noopener noreferrer" className="block text-emerald-900 underline">{visit ? "Open visit-photo viewer" : "Open authorized image viewer"}</a>
          {selected.choices.length === 0 && <p>{visit ? "No current visit photograph is available. Photographs need the owner's permission, an upload during the appointment, a completed scan and preparation." : "No current prepared image is available."}</p>}
          <label className="block">Supporting prepared image<select aria-label="Supporting prepared image" className={input} required value={resource} onChange={event => { setResource(event.target.value); setAttested(false); }}><option value="">Choose an image reference</option>{selected.choices.map((choice, index) => <option key={choice.id} value={choice.id}>{visit ? `Visit photograph ${index + 1}` : `Image ${index + 1} (page ${choice.page})`}</option>)}</select></label>
          <label className="flex items-start gap-3"><input className="mt-1" type="checkbox" required checked={attested} onChange={event => setAttested(event.target.checked)} />{visit ? "I reviewed this photograph from my own visit and this observation describes my own assessment" : "I reviewed this current prepared image and this observation describes my own assessment"}</label>
        </>}
        <button className={button} disabled={outcome !== "not_established" && (!resource || !attested)}>Save preliminary finding</button>
      </fieldset></form>}
      <div className="mt-5 flex flex-wrap gap-4">{selected.can_submit && <button className={button} disabled={busy} onClick={() => void act("submit")}>Submit finding for later review</button>}{selected.can_withdraw && <button className={button} disabled={busy} onClick={() => void act("withdraw")}>Withdraw finding</button>}</div>
      <p className="mt-4 text-sm">Submission preserves this draft. Withdraw it before editing. After a return, or to renew an accepted check, save a fresh observation.</p>
    </>}
    <Link href="/account/verification-assignments" className="mt-8 inline-block text-sm text-emerald-900 underline">Back to assignments</Link>
  </div>;
}
