"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { AccountError, accountMutation } from "@/lib/auth-api";
import { EvidenceDocumentsView } from "@/features/property/evidence-documents-view";

const categories = { identity: "Identity evidence", letting_authority: "Property-specific letting authority", visit_evidence: "Visit evidence", photo_review: "Property photo review" };
type Category = keyof typeof categories;
type Rule = { category: Category; raw_retention_days: number | null; outcome_retention_days: number | null; reviewer_roles: string[]; access_seconds: number | null };
type Values = { state: "draft" | "recorded" | "withdrawn"; processing_reference: string | null; verification_reference: string | null; access_reference: string | null; retention_reference: string | null; incident_reference: string | null; rules: Rule[]; underlying_approval_confirmed: boolean; valid_from: string | null; valid_until: string | null; withdrawal_reason: string | null };
type Detail = { version: number; decision: Values | null; effective_state: string; intake_enabled: false; staff_file_access_enabled: false };
type History = { items: Detail[]; page: number; has_more: boolean };
type OwnerStatus = { policy_version: number; policy_state: string; intake_enabled: false; staff_file_access_enabled: false };
const references = { processing_reference: "Processing procedure reference", verification_reference: "Verification procedure reference", access_reference: "Access procedure reference", retention_reference: "Retention procedure reference", incident_reference: "Incident procedure reference" } as const;
const emptyRule = (category: Category): Rule => ({ category, raw_retention_days: null, outcome_retention_days: null, reviewer_roles: [], access_seconds: null });
const empty = (): Values => ({ state: "draft", processing_reference: null, verification_reference: null, access_reference: null, retention_reference: null, incident_reference: null, rules: Object.keys(categories).map(key => emptyRule(key as Category)), underlying_approval_confirmed: false, valid_from: null, valid_until: null, withdrawal_reason: null });
function inputDate(value: string | null) { return value ? new Intl.DateTimeFormat("sv-SE", { timeZone: "Africa/Lagos", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).format(new Date(value)).replace(" ", "T") : ""; }
async function query<T>(path: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(`/api/v1/${path}`, { cache: "no-store", credentials: "same-origin", signal });
  if (!response.ok) throw new AccountError(response.status, response.status === 401 ? "Sign in again to continue." : "Evidence policy access is unavailable. Check your current permission and reload.");
  return response.json() as Promise<T>;
}

export function EvidencePolicyView({ propertyId }: { propertyId?: string }) {
  const [detail, setDetail] = useState<Detail | null>(null);
  const [history, setHistory] = useState<History | null>(null);
  const [owner, setOwner] = useState<OwnerStatus | null>(null);
  const [values, setValues] = useState<Values>(empty);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const generation = useRef(0);
  const wipe = useCallback(() => { generation.current++; setDetail(null); setHistory(null); setOwner(null); setValues(empty()); setNotice(""); }, []);
  const load = useCallback(async (signal?: AbortSignal) => {
    wipe(); const turn = generation.current; setBusy(true); setError("");
    try {
      if (propertyId) {
        const result = await query<OwnerStatus>(`landlord/properties/${encodeURIComponent(propertyId)}/evidence-status`, signal);
        if (signal?.aborted || turn !== generation.current) return false;
        setOwner(result);
      } else {
        const [view, past] = await Promise.all([query<Detail>("auth/evidence-policy", signal), query<History>("auth/evidence-policy/history", signal)]);
        if (signal?.aborted || turn !== generation.current) return false;
        setDetail(view); setValues(view.decision ?? empty()); setHistory(past);
      }
      return true;
    } catch (failure) {
      if (signal?.aborted || turn !== generation.current) return false;
      if (failure instanceof AccountError && failure.status === 401) window.location.replace("/login");
      setError(failure instanceof Error ? failure.message : "Unable to read evidence policy status.");
      return false;
    } finally { if (!signal?.aborted && turn === generation.current) setBusy(false); }
  }, [propertyId, wipe]);
  useEffect(() => {
    const controller = new AbortController();
    const refresh = () => { if (!document.hidden) void load(controller.signal); };
    const visibility = () => { if (document.hidden) { wipe(); setBusy(false); } else refresh(); };
    refresh(); window.addEventListener("focus", refresh); window.addEventListener("pageshow", refresh); window.addEventListener("pagehide", wipe); document.addEventListener("visibilitychange", visibility);
    return () => { controller.abort(); wipe(); window.removeEventListener("focus", refresh); window.removeEventListener("pageshow", refresh); window.removeEventListener("pagehide", wipe); document.removeEventListener("visibilitychange", visibility); };
  }, [load, wipe]);
  async function save(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault(); if (!detail || busy) return;
    const turn = ++generation.current; setBusy(true); setError(""); setNotice("");
    try {
      await accountMutation<Detail>("evidence-policy", { ...values, expected_version: detail.version, withdrawal_reason: values.state === "withdrawn" ? values.withdrawal_reason : null });
      if (turn !== generation.current) return;
      if (await load()) setNotice("Policy metadata revision recorded. Document intake and staff file viewing remain blocked.");
    } catch (failure) {
      if (turn !== generation.current) return;
      wipe(); setBusy(false); setError(`${failure instanceof Error ? failure.message : "The save result is uncertain."} Reload policy to check the recorded result before trying again.`);
    }
  }
  async function past(page: number) {
    const turn = ++generation.current; setBusy(true); setError("");
    try { const result = await query<History>(`auth/evidence-policy/history?page=${page}`); if (turn === generation.current) setHistory(result); }
    catch { if (turn === generation.current) { wipe(); setBusy(false); setError("Policy access changed. Reload policy before continuing."); } }
    finally { if (turn === generation.current) setBusy(false); }
  }
  function changeRule(category: Category, update: Partial<Rule>) { setValues(v => ({ ...v, rules: [...v.rules.filter(rule => rule.category !== category), { ...(v.rules.find(rule => rule.category === category) ?? emptyRule(category)), ...update }] })); }
  const control = "mt-2 block w-full min-w-0 rounded-lg border border-stone-300 bg-white p-3 text-sm";
  return <div className="min-w-0 break-words">
    <h1 className="text-2xl font-semibold">{propertyId ? "Evidence status" : "Evidence access and retention policy"}</h1>
    <p className="mt-4 rounded-lg bg-amber-50 p-4 text-sm">Document upload and staff file viewing are not available yet. Use synthetic decisions only in this local prototype. Recording policy metadata does not activate evidence access or verify a property.</p>
    {error && <p role="alert" className="mt-4 rounded-lg bg-red-50 p-4 text-sm text-red-800">{error}</p>}
    {notice && <p role="status" className="mt-4 rounded-lg bg-emerald-50 p-4 text-sm">{notice}</p>}
    <button type="button" disabled={busy} onClick={() => void load()} className="mt-5 underline disabled:opacity-50">Reload policy</button>
    {busy && <p role="status" className="mt-4 text-sm">Checking current access…</p>}
    {owner && <p className="mt-5 text-sm">Policy revision: {owner.policy_version} · {owner.policy_state}. You can continue preparing your private draft. Do not send identity documents by email or through property photo uploads.</p>}
    {owner && propertyId && <EvidenceDocumentsView propertyId={propertyId} />}
    {detail && <>
      <p className="mt-5 text-sm" data-testid="policy-version">Recorded revision: {detail.version} · {detail.effective_state}</p>
      <form onSubmit={save} className="mt-6 space-y-5">
        <fieldset disabled={busy} className="min-w-0 space-y-5 disabled:opacity-60">
          <legend className="font-semibold">Existing operator decision metadata</legend>
          <div><label htmlFor="evidence-policy-state" className="text-sm">Policy state</label><select id="evidence-policy-state" className={control} value={values.state} onChange={e => setValues(v => ({ ...v, state: e.target.value as Values["state"] }))}><option value="draft">Draft</option><option value="recorded">Record existing decision</option><option value="withdrawn">Withdraw metadata</option></select></div>
          {Object.entries(references).map(([key, label]) => <label key={key} className="block text-sm">{label}<input className={control} maxLength={80} pattern="[A-Z](?:[A-Z0-9_]|-){2,79}" value={values[key as keyof typeof references] ?? ""} onChange={e => setValues(v => ({ ...v, [key]: e.target.value || null }))} /></label>)}
          <p className="text-sm text-stone-600">Use internal reference codes such as SYNTH-PROCEDURE-01, never document contents, identity numbers, names, email addresses or URLs.</p>
          {Object.entries(categories).map(([key, title]) => {
            const category = key as Category; const rule = values.rules.find(item => item.category === category) ?? emptyRule(category);
            return <fieldset key={key} className="min-w-0 space-y-3 rounded-lg border border-stone-200 p-4"><legend className="px-1 text-sm font-semibold">{title}</legend>
              <label className="block text-sm">Raw retention days from collection<input type="number" min={1} max={3650} step={1} className={control} value={rule.raw_retention_days ?? ""} onChange={e => changeRule(category, { raw_retention_days: e.target.value ? Number(e.target.value) : null })} /></label>
              <label className="block text-sm">Minimal outcome retention days from recording<input type="number" min={1} max={3650} step={1} className={control} value={rule.outcome_retention_days ?? ""} onChange={e => changeRule(category, { outcome_retention_days: e.target.value ? Number(e.target.value) : null })} /></label>
              <label className="block text-sm">Maximum access duration in seconds<input type="number" min={30} max={300} step={1} className={control} value={rule.access_seconds ?? ""} onChange={e => changeRule(category, { access_seconds: e.target.value ? Number(e.target.value) : null })} /></label>
              <p className="text-sm">Reviewer roles in the existing procedure</p>
              {[ ["administrator", "Administrator"], ["property_verifier", "Assigned property verifier"] ].map(([role, label]) => <label key={role} className="flex items-start gap-2 text-sm"><input type="checkbox" checked={rule.reviewer_roles.includes(role)} onChange={e => changeRule(category, { reviewer_roles: e.target.checked ? [...rule.reviewer_roles, role] : rule.reviewer_roles.filter(item => item !== role) })} />{label}</label>)}
            </fieldset>;
          })}
          <p className="text-sm text-stone-600">Leave undecided durations blank. These fields do not schedule deletion or grant staff access. The operator must approve the actual procedure separately.</p>
          <label className="block text-sm">Effective from (Abuja time)<input type="datetime-local" className={control} value={inputDate(values.valid_from)} onChange={e => setValues(v => ({ ...v, valid_from: e.target.value ? new Date(`${e.target.value}+01:00`).toISOString() : null }))} /></label>
          <label className="block text-sm">Review deadline (Abuja time)<input type="datetime-local" className={control} value={inputDate(values.valid_until)} onChange={e => setValues(v => ({ ...v, valid_until: e.target.value ? new Date(`${e.target.value}+01:00`).toISOString() : null }))} /></label>
          <label className="flex items-start gap-2 text-sm"><input type="checkbox" checked={values.underlying_approval_confirmed} onChange={e => setValues(v => ({ ...v, underlying_approval_confirmed: e.target.checked }))} />The referenced operator procedures already have documented approval (synthetic confirmation for local tests).</label>
          {values.state === "withdrawn" && <div><label htmlFor="evidence-withdrawal" className="text-sm">Withdrawal reason</label><select id="evidence-withdrawal" required className={control} value={values.withdrawal_reason ?? ""} onChange={e => setValues(v => ({ ...v, withdrawal_reason: e.target.value || null }))}><option value="">Choose a reason</option><option value="policy_change">Policy change</option><option value="access_concern">Access concern</option><option value="procedure_unavailable">Procedure unavailable</option></select></div>}
          <button type="submit" className="w-full rounded-lg bg-emerald-950 p-3 text-sm text-white">Record policy revision</button>
        </fieldset>
      </form>
      {history && <section className="mt-8" aria-label="Policy history"><h2 className="font-semibold">Retained policy history</h2><ol className="mt-3 space-y-2 text-sm">{history.items.map(item => <li key={item.version}>Revision {item.version}: {item.decision?.state}. File access remains blocked.</li>)}</ol><nav className="mt-4 flex gap-5 text-sm" aria-label="Policy history pages"><button disabled={busy || history.page === 1} onClick={() => void past(history.page - 1)} className="underline disabled:opacity-50">Previous policy history</button><button disabled={busy || !history.has_more} onClick={() => void past(history.page + 1)} className="underline disabled:opacity-50">Next policy history</button></nav></section>}
    </>}
    <Link href={propertyId ? "/landlord/properties" : "/account/security"} className="mt-7 block text-sm underline">{propertyId ? "Back to private drafts" : "Account security"}</Link>
  </div>;
}
