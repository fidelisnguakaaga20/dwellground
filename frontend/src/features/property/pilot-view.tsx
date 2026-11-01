"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { AccountError, accountMutation } from "@/lib/auth-api";

type State = "draft" | "approved" | "withdrawn";
type Place = { id: string; kind: string; label: string };
type Catalog = { items: Place[]; path: Place[]; page: number; has_more: boolean };
type Values = {
  state: State; region_id: string | null; neighborhood_ids: string[]; include_localities: boolean;
  property_types: string[]; information_categories: string[];
  coverage_reference: string | null; verification_reference: string | null;
  responsibility_reference: string | null; privacy_reference: string | null;
  fct_confirmed: boolean; operating_decision_confirmed: boolean;
  valid_from: string | null; valid_until: string | null;
  identity_days: number; authority_days: number; visit_days: number;
  withdrawal_reason: string | null;
};
type Detail = { version: number; decision: Values | null; effective_state: string; server_time: string; recorded_at: string | null };
type History = { items: Detail[]; page: number; has_more: boolean };
const empty = (): Values => ({ state: "draft", region_id: null, neighborhood_ids: [], include_localities: false, property_types: [], information_categories: [], coverage_reference: null, verification_reference: null, responsibility_reference: null, privacy_reference: null, fct_confirmed: false, operating_decision_confirmed: false, valid_from: null, valid_until: null, identity_days: 180, authority_days: 180, visit_days: 90, withdrawal_reason: null });
const properties = { self_contained: "Self-contained units", flat: "Flats", house: "Residential houses" };
const categories = { road_access: "Road access", transport: "Transport options", amenities: "Markets and amenities", water: "Water arrangements", electricity: "Electricity observations", drainage: "Drainage concerns", commuting: "Practical commuting notes" };
const references = { coverage_reference: "Coverage and boundary decision reference", verification_reference: "Verification procedure reference", responsibility_reference: "Reviewer responsibility reference", privacy_reference: "Privacy and retention reference" } as const;
function inputDate(value: string | null) {
  return value ? new Intl.DateTimeFormat("sv-SE", { timeZone: "Africa/Lagos", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).format(new Date(value)).replace(" ", "T") : "";
}

async function query<T>(url: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(`/api/v1/auth/${url}`, { cache: "no-store", credentials: "same-origin", signal });
  if (!response.ok) throw new AccountError(response.status, response.status === 401 ? "Sign in again to continue." : "Pilot decision access is unavailable. Check your current permission and reload.");
  return response.json() as Promise<T>;
}

export function PilotView() {
  const [detail, setDetail] = useState<Detail | null>(null);
  const [values, setValues] = useState<Values>(empty);
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [history, setHistory] = useState<History | null>(null);
  const [selected, setSelected] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [parent, setParent] = useState<string | null>(null);
  const generation = useRef(0);
  const clear = useCallback(() => { generation.current++; setDetail(null); setValues(empty()); setCatalog(null); setHistory(null); setSelected({}); setNotice(""); }, []);
  const load = useCallback(async (signal?: AbortSignal) => {
    clear(); const turn = generation.current; setBusy(true); setError(""); setParent(null);
    try {
      const [view, places, past] = await Promise.all([query<Detail>("pilot", signal), query<Catalog>("geography", signal), query<History>("pilot/history", signal)]);
      const names: Record<string, string> = {};
      for (const id of view.decision?.neighborhood_ids ?? []) {
        const path = await query<Catalog>(`geography?parent_id=${encodeURIComponent(id)}`, signal);
        names[id] = path.path.map(item => item.label).join(" / ");
      }
      if (signal?.aborted || turn !== generation.current) return;
      setDetail(view); setValues(view.decision ?? empty()); setCatalog(places); setHistory(past); setSelected(names);
    } catch (failure) {
      if (signal?.aborted || turn !== generation.current) return;
      clear(); if (failure instanceof AccountError && failure.status === 401) window.location.replace("/login");
      setError(failure instanceof Error ? failure.message : "Unable to read pilot decisions. Reload to continue.");
    } finally { if (!signal?.aborted && (turn === generation.current || generation.current === turn + 1)) setBusy(false); }
  }, [clear]);
  useEffect(() => {
    const controller = new AbortController();
    const refresh = () => { void load(controller.signal); };
    const visibility = () => { if (document.hidden) clear(); else refresh(); };
    refresh(); window.addEventListener("focus", refresh); window.addEventListener("pageshow", refresh); window.addEventListener("pagehide", clear); document.addEventListener("visibilitychange", visibility);
    return () => { controller.abort(); clear(); window.removeEventListener("focus", refresh); window.removeEventListener("pageshow", refresh); window.removeEventListener("pagehide", clear); document.removeEventListener("visibilitychange", visibility); };
  }, [clear, load]);

  async function browse(node: string | null, page = 1) {
    const turn = ++generation.current; setBusy(true); setError("");
    try {
      const places = await query<Catalog>(`geography?page=${page}${node ? `&parent_id=${encodeURIComponent(node)}` : ""}`);
      if (turn === generation.current) { setCatalog(places); setParent(node); }
    } catch { if (turn === generation.current) { clear(); setError("Location access changed. Reload decisions before continuing."); } }
    finally { if (turn === generation.current || generation.current === turn + 1) setBusy(false); }
  }
  function toggle(key: "property_types" | "information_categories", item: string) {
    setValues(v => ({ ...v, [key]: v[key].includes(item) ? v[key].filter(value => value !== item) : [...v[key], item] }));
  }
  async function save(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault(); if (!detail || busy) return;
    const turn = ++generation.current; setBusy(true); setError(""); setNotice("");
    try {
      await accountMutation<Detail>("pilot", { ...values, withdrawal_reason: values.state === "withdrawn" ? values.withdrawal_reason : null, expected_version: detail.version });
      if (turn !== generation.current) return;
      await load(); setNotice("Decision revision recorded. Coverage is separate from property verification and publication.");
    } catch (failure) {
      if (turn !== generation.current) return;
      clear(); setError(`${failure instanceof Error ? failure.message : "The save result is uncertain."} Reload decisions to check the recorded result before trying again.`); setBusy(false);
    }
  }
  const control = "mt-2 block w-full min-w-0 rounded-lg border border-stone-300 bg-white p-3 text-sm";
  const here = catalog?.path.at(-1);
  return <div className="min-w-0 break-words">
    <h1 className="text-2xl font-semibold">Pilot operating decisions</h1>
    <p className="mt-4 rounded-lg bg-amber-50 p-4 text-sm">Record an existing operator decision, not a completed property check. Use synthetic decisions only in this local prototype. Real coverage, evidence procedures and retention arrangements still require operator approval.</p>
    {error && <p role="alert" className="mt-4 text-sm text-red-900">{error}</p>}
    {notice && <p role="status" className="mt-4 text-sm">{notice}</p>}
    <button type="button" disabled={busy} onClick={() => void load()} className="mt-4 underline disabled:opacity-50">Reload decisions</button>
    {busy && <p className="mt-4 text-sm">Loading decisions…</p>}
    {detail && <>
      <p className="mt-4 text-sm">Recorded revision: {detail.version} · Current decision: {detail.effective_state}</p>
      <form onSubmit={save} className="mt-6 space-y-5">
        <fieldset disabled={busy} className="min-w-0 space-y-5">
          <legend className="font-semibold">Record a replacement revision</legend>
          <div><label htmlFor="pilot-decision-state" className="block text-sm">Decision state</label><select id="pilot-decision-state" className={control} value={values.state} onChange={e => setValues(v => ({ ...v, state: e.target.value as State }))}><option value="draft">Draft</option><option value="approved">Record operator approval</option><option value="withdrawn">Withdraw</option></select></div>
          <fieldset className="min-w-0 rounded-lg border border-stone-200 p-3">
            <legend className="text-sm font-semibold">Pilot neighborhoods</legend>
            <p className="text-sm">Browse the provisional catalog and choose exactly two neighborhoods for an approved decision. Catalog names alone do not establish FCT boundaries.</p>
            <ul className="mt-3 space-y-2 text-sm">{values.neighborhood_ids.map(id => <li key={id}>{selected[id] ?? "Selected neighborhood"} <button type="button" className="underline" onClick={() => setValues(v => ({ ...v, neighborhood_ids: v.neighborhood_ids.filter(item => item !== id) }))}>Remove neighborhood</button></li>)}</ul>
            {catalog && <>
              <nav aria-label="Pilot catalog path" className="mt-3 flex flex-wrap gap-3 text-sm"><button type="button" onClick={() => void browse(null)} className="underline">Countries</button>{catalog.path.map(item => <button type="button" key={item.id} onClick={() => void browse(item.id)} className="underline">{item.label}</button>)}</nav>
              <ul className="mt-3 space-y-2 text-sm">{catalog.items.filter(item => item.kind !== "locality").map(item => <li key={item.id}><button type="button" className="underline" onClick={() => void browse(item.id)}>{item.label}</button></li>)}</ul>
              {here?.kind === "neighborhood" && <button type="button" disabled={values.neighborhood_ids.includes(here.id) || values.neighborhood_ids.length >= 2} className="mt-3 underline disabled:opacity-50" onClick={() => {
                const region = catalog.path.find(item => item.kind === "region");
                setSelected(v => ({ ...v, [here.id]: catalog.path.map(item => item.label).join(" / ") }));
                setValues(v => ({ ...v, region_id: region?.id ?? null, neighborhood_ids: [...v.neighborhood_ids, here.id] }));
              }}>Include this neighborhood</button>}
              <div className="mt-3 flex gap-4"><button type="button" disabled={catalog.page <= 1} onClick={() => void browse(parent, catalog.page - 1)} className="text-sm underline disabled:opacity-50">Previous places</button><button type="button" disabled={!catalog.has_more} onClick={() => void browse(parent, catalog.page + 1)} className="text-sm underline disabled:opacity-50">Next places</button></div>
            </>}
            <label className="mt-4 flex gap-3 text-sm"><input type="checkbox" checked={values.include_localities} onChange={e => setValues(v => ({ ...v, include_localities: e.target.checked }))} />Include catalog estates/localities within these neighborhoods in the recorded boundary decision</label>
          </fieldset>
          <fieldset><legend className="text-sm font-semibold">Supported rental types</legend>{Object.entries(properties).map(([key, label]) => <label key={key} className="mt-3 flex gap-3 text-sm"><input type="checkbox" checked={values.property_types.includes(key)} onChange={() => toggle("property_types", key)} />{label}</label>)}</fieldset>
          <fieldset><legend className="text-sm font-semibold">Supported area-information categories</legend>{Object.entries(categories).map(([key, label]) => <label key={key} className="mt-3 flex gap-3 text-sm"><input type="checkbox" checked={values.information_categories.includes(key)} onChange={() => toggle("information_categories", key)} />{label}</label>)}</fieldset>
          <p className="text-sm text-stone-600">Enter internal decision codes only, using uppercase letters, numbers, underscores or hyphens. Do not paste documents, names, addresses or contact details.</p>
          {Object.entries(references).map(([key, label]) => <label key={key} className="block text-sm">{label}<input className={control} maxLength={80} pattern="[A-Z][A-Z0-9_-]{2,79}" value={values[key as keyof typeof references] ?? ""} onChange={e => setValues(v => ({ ...v, [key]: e.target.value || null }))} autoComplete="off" /></label>)}
          <label className="block text-sm">Effective from (Abuja time)<input type="datetime-local" className={control} value={inputDate(values.valid_from)} onChange={e => setValues(v => ({ ...v, valid_from: e.target.value ? `${e.target.value}:00+01:00` : null }))} /></label>
          <label className="block text-sm">Decision valid until (Abuja time)<input type="datetime-local" className={control} value={inputDate(values.valid_until)} onChange={e => setValues(v => ({ ...v, valid_until: e.target.value ? `${e.target.value}:00+01:00` : null }))} /></label>
          {([ ["identity_days", "Identity review maximum days", 180], ["authority_days", "Authority review maximum days", 180], ["visit_days", "Visit review maximum days", 90] ] as const).map(([key, label, max]) => <label key={key} className="block text-sm">{label}<input type="number" min={1} max={max} required className={control} value={values[key]} onChange={e => setValues(v => ({ ...v, [key]: Number(e.target.value) }))} /></label>)}
          <label className="flex gap-3 text-sm"><input type="checkbox" checked={values.fct_confirmed} onChange={e => setValues(v => ({ ...v, fct_confirmed: e.target.checked }))} />The referenced boundary decision confirms these areas are within FCT</label>
          <label className="flex gap-3 text-sm"><input type="checkbox" checked={values.operating_decision_confirmed} onChange={e => setValues(v => ({ ...v, operating_decision_confirmed: e.target.checked }))} />The operator has already approved the referenced verification, responsibility and privacy procedures</label>
          {values.state === "withdrawn" && <div><label htmlFor="pilot-withdrawal-reason" className="block text-sm">Withdrawal reason</label><select id="pilot-withdrawal-reason" required className={control} value={values.withdrawal_reason ?? ""} onChange={e => setValues(v => ({ ...v, withdrawal_reason: e.target.value || null }))}><option value="">Choose a reason</option><option value="capacity">Service capacity</option><option value="policy_change">Policy change</option><option value="coverage_change">Coverage change</option></select></div>}
          <button type="submit" className="rounded-lg bg-emerald-900 px-4 py-3 text-sm text-white disabled:opacity-50">Record decision revision</button>
        </fieldset>
      </form>
      {history && <section className="mt-8"><h2 className="font-semibold">Retained decision history</h2><ul className="mt-3 space-y-2 text-sm">{history.items.map(item => <li key={item.version}>Revision {item.version} · {item.decision?.state} · {item.recorded_at && new Date(item.recorded_at).toLocaleString("en-NG", { timeZone: "Africa/Lagos" })}</li>)}</ul><p className="mt-3 text-sm">{history.has_more ? "More history is retained; use the next page." : "End of retained history."}</p><div className="mt-3 flex gap-4"><button type="button" disabled={busy || history.page <= 1} className="underline disabled:opacity-50" onClick={() => void historyPage(history.page - 1)}>Previous history</button><button type="button" disabled={busy || !history.has_more} className="underline disabled:opacity-50" onClick={() => void historyPage(history.page + 1)}>Next history</button></div></section>}
    </>}
    <Link href="/account/security" className="mt-6 inline-block text-sm underline">Back to account security</Link>
  </div>;

  async function historyPage(page: number) {
    const turn = ++generation.current; setBusy(true);
    try { const result = await query<History>(`pilot/history?page=${page}`); if (turn === generation.current) setHistory(result); }
    catch { if (turn === generation.current) { clear(); setError("History access changed. Reload decisions."); } }
    finally { if (turn === generation.current || generation.current === turn + 1) setBusy(false); }
  }
}
