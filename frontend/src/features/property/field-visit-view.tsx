"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { AccountError, accountMutation, propertyMutation } from "@/lib/auth-api";

type Visit = {
  property_id: string; version: number; assignment_version: number; review_version: number;
  context_digest: string; state: string; effective_state: string; starts_at: string | null;
  ends_at: string | null; deadline: string | null; server_time: string; can_propose: boolean;
  can_consent: boolean; can_decline: boolean; can_cancel: boolean; synthetic_mode: boolean;
};
const states: Record<string, string> = { unplanned: "No visit proposed", proposed: "Awaiting owner consent", consented: "Owner agreed to this time", declined: "Owner declined this time", cancelled: "Visit arrangement cancelled", stale: "Changed assignment or listing — agreement no longer current", expired: "Appointment deadline passed — no completed visit recorded" };

export function FieldVisitView({ propertyId, ownerView = false }: { propertyId: string; ownerView?: boolean }) {
  const [visit, setVisit] = useState<Visit | null>(null);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [starts, setStarts] = useState("");
  const [ends, setEnds] = useState("");
  const [agree, setAgree] = useState(false);
  const generation = useRef(0);
  const ownerPath = `/${encodeURIComponent(propertyId)}/field-visit`;
  const staffPath = `field-visits/${encodeURIComponent(propertyId)}`;
  const url = ownerView ? `/api/v1/landlord/properties${ownerPath}` : `/api/v1/auth/${staffPath}`;
  const clear = useCallback(() => { generation.current++; setVisit(null); setStarts(""); setEnds(""); setAgree(false); setNotice(""); }, []);
  const load = useCallback(async (signal?: AbortSignal) => {
    const current = ++generation.current;
    setBusy(true); setVisit(null); setAgree(false); setStarts(""); setEnds(""); setNotice("");
    try {
      const response = await fetch(url, { credentials: "same-origin", cache: "no-store", signal });
      const body = await response.json();
      if (!response.ok) throw new AccountError(response.status, body.detail ?? "Visit details are unavailable.");
      if (signal?.aborted || generation.current !== current) return;
      setVisit(body as Visit); setError("");
    } catch (failure) {
      if (signal?.aborted || generation.current !== current) return;
      if (failure instanceof AccountError && failure.status === 401) window.location.replace("/login");
      setError(failure instanceof Error ? failure.message : "Visit details are unavailable. Reload before continuing.");
    } finally { if (!signal?.aborted && generation.current === current) setBusy(false); }
  }, [url]);
  useEffect(() => {
    const controller = new AbortController();
    const refresh = () => { if (!document.hidden) void load(controller.signal); };
    const hidden = () => { clear(); if (!document.hidden) refresh(); };
    refresh();
    window.addEventListener("focus", refresh); window.addEventListener("pageshow", refresh);
    window.addEventListener("pagehide", clear); document.addEventListener("visibilitychange", hidden);
    return () => { controller.abort(); clear(); window.removeEventListener("focus", refresh); window.removeEventListener("pageshow", refresh); window.removeEventListener("pagehide", clear); document.removeEventListener("visibilitychange", hidden); };
  }, [clear, load]);
  useEffect(() => {
    if (!visit || !["proposed", "consented"].includes(visit.effective_state)) return;
    const deadlines = [visit.deadline, visit.ends_at, visit.state === "proposed" ? visit.starts_at : null].filter((item): item is string => item !== null);
    const remaining = Math.min(...deadlines.map(value => new Date(value).getTime())) - new Date(visit.server_time).getTime();
    if (remaining <= 0) return;
    const timer = window.setTimeout(() => { clear(); void load(); }, Math.min(remaining, 2_147_000_000));
    return () => window.clearTimeout(timer);
  }, [visit, clear, load]);
  async function act(action: "proposed" | "consented" | "declined" | "cancelled") {
    if (!visit || busy || (action === "consented" && !agree)) return;
    const current = ++generation.current;
    setBusy(true); setError(""); setNotice("");
    try {
      const expected = { expected_version: visit.version, expected_assignment_version: visit.assignment_version, expected_review_version: visit.review_version, expected_context: visit.context_digest };
      const result = ownerView
        ? await propertyMutation<Visit>(ownerPath, { ...expected, action })
        : await accountMutation<Visit>(staffPath, { ...expected, starts_at: new Date(starts).toISOString(), ends_at: new Date(ends).toISOString() });
      if (current !== generation.current) return;
      setVisit(result); setStarts(""); setEnds(""); setAgree(false);
      setNotice("Appointment decision recorded. No property visit or check has been completed.");
    } catch (failure) {
      if (current !== generation.current) return;
      setVisit(null); setStarts(""); setEnds(""); setAgree(false);
      if (failure instanceof AccountError && failure.status === 401) window.location.replace("/login");
      setError(`${failure instanceof Error ? failure.message : "The result is uncertain."} Reload visit details to check whether the action was recorded before trying again.`);
    } finally { if (current === generation.current) setBusy(false); }
  }
  const button = "rounded-lg border border-stone-300 px-4 py-3 text-sm disabled:opacity-50";
  const date = (value: string) => new Date(value).toLocaleString("en-NG", { timeZoneName: "short" });
  return <div className="min-w-0 break-words">
    <h1 className="text-2xl font-semibold">Verification visit appointment</h1>
    <p className="mt-4 text-sm">Agree on a time before a verification visit. This is separate from a tenant viewing. Agreement covers the proposed time only; it does not release addresses, contacts or private files, or grant permission to enter or take photographs.</p>
    {error && <p role="alert" className="mt-4 text-sm text-red-900">{error}</p>}
    {notice && <p role="status" className="mt-4 text-sm text-emerald-900">{notice}</p>}
    <button className={`mt-5 ${button}`} disabled={busy} onClick={() => void load()}>Reload visit details</button>
    {!visit ? <p role="status" className="mt-5">{busy ? "Loading visit details…" : "Reload before continuing."}</p> : <>
      <p className="mt-5 rounded-lg bg-amber-50 p-4 text-sm">{visit.synthetic_mode ? "Generated test appointments only. Real field visits remain disabled." : "Real visit scheduling is disabled while operating arrangements are being prepared."}</p>
      <section aria-label="Current visit arrangement" className="mt-5 space-y-3 rounded-lg border border-stone-200 p-4 text-sm">
        <h2 className="font-semibold" data-testid="visit-status">{states[visit.effective_state]}</h2>
        <p className="break-all">Property reference: {visit.property_id}</p><p>Appointment version {visit.version}</p>
        {visit.starts_at && visit.ends_at && <p>Proposed time: <time dateTime={visit.starts_at}>{date(visit.starts_at)}</time> to <time dateTime={visit.ends_at}>{date(visit.ends_at)}</time></p>}
        <p>A scheduled or agreed appointment is not proof that a visit happened or that any verification check passed.</p>
      </section>
      {visit.can_propose && <form className="mt-6" onSubmit={event => { event.preventDefault(); void act("proposed"); }}><fieldset disabled={busy} className="space-y-4"><legend className="font-semibold">Propose a time for owner consent</legend><label className="block">Starts (your local time)<input type="datetime-local" required value={starts} onChange={event => setStarts(event.target.value)} className="mt-2 block w-full rounded-lg border p-3" /></label><label className="block">Ends (your local time)<input type="datetime-local" required value={ends} onChange={event => setEnds(event.target.value)} className="mt-2 block w-full rounded-lg border p-3" /></label><p className="text-sm">Up to two hours. {visit.deadline && `Must end by ${date(visit.deadline)}.`} A replacement proposal requires fresh owner consent.</p><button className={button} disabled={!starts || !ends}>Propose visit time</button></fieldset></form>}
      {ownerView && <div className="mt-6 flex flex-col items-start gap-4">
        {visit.can_consent && <><label className="flex items-start gap-3 text-sm"><input type="checkbox" checked={agree} onChange={event => setAgree(event.target.checked)} disabled={busy} className="mt-1" />I agree to this proposed time only</label><button disabled={busy || !agree} onClick={() => void act("consented")} className={button}>Agree to proposed time</button></>}
        {visit.can_decline && <button disabled={busy} onClick={() => void act("declined")} className={button}>Decline proposed time</button>}
        {visit.can_cancel && <button disabled={busy} onClick={() => void act("cancelled")} className={button}>Cancel visit arrangement</button>}
      </div>}
    </>}
    <Link href={ownerView ? `/landlord/properties/${encodeURIComponent(propertyId)}/visit-photos` : `/account/visit-photos/${encodeURIComponent(propertyId)}`} className="mt-6 block text-sm text-emerald-900 underline">Separate visit-photo permission and records</Link>
    <Link href={ownerView ? `/landlord/properties/${encodeURIComponent(propertyId)}/review` : "/account/verification-assignments"} className="mt-8 inline-block text-sm text-emerald-900 underline">{ownerView ? "Review checklist" : "Back to assignments"}</Link>
  </div>;
}
