"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { AccountError, accountMutation, propertyMutation, propertyQuery } from "@/lib/auth-api";

type Kind = "country" | "region" | "administrative_unit" | "neighborhood" | "locality";
type Place = { id: string; parent_id: string | null; kind: Kind; label: string; pilot_approved: false };
type Catalog = { items: Place[]; path: Place[]; page: number; has_more: boolean; can_manage: boolean };
type Saved = { node_id: string | null; path: Place[]; version: number; property_version: number; can_update: boolean; pilot_approved: false };
const children: Record<string, Kind[]> = { root: ["country"], country: ["region"], region: ["administrative_unit", "neighborhood"], administrative_unit: ["neighborhood"], neighborhood: ["locality"], locality: [] };
const labels: Record<Kind, string> = { country: "Country", region: "State, FCT or region", administrative_unit: "Applicable administrative unit", neighborhood: "Neighborhood", locality: "Estate or locality" };

export function LocationView({ propertyId, embedded = false }: { propertyId?: string; embedded?: boolean }) {
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [saved, setSaved] = useState<Saved | null>(null);
  const [choice, setChoice] = useState<string | null>(null);
  const [choiceLabel, setChoiceLabel] = useState("Unknown");
  const [parent, setParent] = useState<string | null>(null);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [label, setLabel] = useState("");
  const [kind, setKind] = useState<Kind>("country");
  const generation = useRef(0);
  const locationPath = `/${encodeURIComponent(propertyId ?? "")}/location`;
  const clear = useCallback(() => { generation.current++; setCatalog(null); setSaved(null); setChoice(null); setChoiceLabel("Unknown"); setNotice(""); setLabel(""); }, []);
  const load = useCallback(async (node: string | null = null, page = 1, signal?: AbortSignal) => {
    const current = ++generation.current;
    setBusy(true); setCatalog(null); setSaved(null); setNotice(""); setChoice(null); setChoiceLabel("Unknown"); setLabel("");
    try {
      const params = new URLSearchParams({ page: String(page) });
      if (node) params.set("parent_id", node);
      const [response, location] = await Promise.all([
        fetch(`/api/v1/auth/geography?${params}`, { cache: "no-store", credentials: "same-origin", signal }),
        propertyId ? propertyQuery<Saved>(locationPath, signal) : Promise.resolve(null),
      ]);
      if (!response.ok) throw new AccountError(response.status, response.status === 401 ? "Sign in to continue." : "Catalog access is unavailable. Check your permissions and reload.");
      const result = await response.json() as Catalog;
      if (signal?.aborted || current !== generation.current) return;
      setCatalog(result); setSaved(location); setParent(node); setError("");
      setChoice(location?.node_id ?? null); setChoiceLabel(location?.path.map((item) => item.label).join(" / ") || "Unknown");
      setKind(children[result.path.at(-1)?.kind ?? "root"][0] ?? "country");
    } catch (failure) {
      if (signal?.aborted || current !== generation.current) return;
      if (failure instanceof AccountError && failure.status === 401) window.location.replace("/login");
      setError(failure instanceof Error ? failure.message : "Unable to load locations. Reload before continuing.");
    } finally { if (!signal?.aborted && current === generation.current) setBusy(false); }
  }, [locationPath, propertyId]);
  useEffect(() => {
    const controller = new AbortController();
    const refresh = () => { void load(null, 1, controller.signal); };
    refresh(); window.addEventListener("focus", refresh); window.addEventListener("pageshow", refresh); window.addEventListener("pagehide", clear);
    return () => { controller.abort(); clear(); window.removeEventListener("focus", refresh); window.removeEventListener("pageshow", refresh); window.removeEventListener("pagehide", clear); };
  }, [clear, load]);

  async function save(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!saved || busy || !saved.can_update) return;
    const current = ++generation.current; setBusy(true); setError(""); setNotice("");
    try {
      const result = await propertyMutation<Saved>(locationPath, { node_id: choice, expected_version: saved.version, expected_property_version: saved.property_version });
      if (current !== generation.current) return;
      setSaved(result); setNotice("Provisional area saved. Recheck availability before submitting for review. Coverage remains unapproved.");
    } catch (failure) {
      if (current !== generation.current) return;
      setSaved(null); setCatalog(null); setChoice(null); setChoiceLabel("Unknown");
      setError(`${failure instanceof Error ? failure.message : "Save result is uncertain."} Reload locations to check the recorded result before trying again.`);
    } finally { if (current === generation.current) setBusy(false); }
  }
  async function create(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || !catalog?.can_manage) return;
    const current = ++generation.current; setBusy(true); setError(""); setNotice("");
    try {
      await accountMutation<Place>("geography", { request_id: crypto.randomUUID(), parent_id: parent, kind, label });
      if (current !== generation.current) return;
      await load(parent); setNotice("Provisional catalog entry recorded. It does not approve pilot coverage.");
    } catch (failure) {
      if (current !== generation.current) return;
      setCatalog(null); setLabel(""); setError(`${failure instanceof Error ? failure.message : "Create result is uncertain."} Reload locations to check the catalog before trying again.`);
    } finally { if (current === generation.current) setBusy(false); }
  }
  const here = catalog?.path.at(-1);
  const childKinds = children[here?.kind ?? "root"];
  const control = "mt-2 block w-full rounded-lg border border-stone-300 bg-white p-3 text-sm";
  return <div className="min-w-0 break-words">
    {!embedded && <><h1 className="text-2xl font-semibold">{propertyId ? "Property area" : "Provisional location catalog"}</h1>
    <p className="mt-4 rounded-lg bg-amber-50 p-4 text-sm">All catalog places are provisional. No pilot neighborhoods or coverage are approved. Selecting an area does not verify a property, share its address or publish a listing. Use synthetic place names for this local prototype.</p></>}
    {error && <p role="alert" className="mt-4 text-sm text-red-900">{error}</p>}
    {notice && <p role="status" className="mt-4 text-sm text-emerald-900">{notice}</p>}
    <button disabled={busy} onClick={() => void load(parent)} className="mt-5 text-sm underline disabled:opacity-40">Reload locations</button>
    {!catalog ? <p role="status" className="mt-4">{busy ? "Loading locations…" : "Locations unavailable. Reload before continuing."}</p> : <>
      {saved && <section aria-label="Saved property area" className="mt-5 rounded-lg bg-stone-50 p-4 text-sm"><p>Saved area: <strong data-testid="saved-location">{saved.path.map((item) => item.label).join(" / ") || "Unknown"}</strong></p><p className="mt-2">Selection version {saved.version} · Property version {saved.property_version} · Coverage unapproved</p>{!saved.can_update && <p className="mt-2">Archived property: saved area is read-only.</p>}</section>}
      <section aria-label="Browse provisional places" className="mt-5 text-sm">
        <h2 className="font-semibold">{catalog.path.map((item) => item.label).join(" / ") || "Countries"}</h2>
        <button disabled={busy || !here} onClick={() => void load(here?.parent_id ?? null)} className="mt-3 underline disabled:opacity-40">Up one level</button>
        {catalog.items.length === 0 && <p className="mt-4">No provisional places here yet. A privileged administrator can prepare synthetic catalog entries.</p>}
        <ul className="mt-4 space-y-3">{catalog.items.map((item) => <li key={item.id} className="rounded-lg border border-stone-200 p-3"><p className="break-words">{item.label} · {labels[item.kind]} · Provisional</p><button disabled={busy} onClick={() => void load(item.id)} className="mt-2 underline disabled:opacity-40">Browse {item.label}</button></li>)}</ul>
        <div className="mt-4 flex gap-4"><button disabled={busy || catalog.page === 1} onClick={() => void load(parent, catalog.page - 1)} className="underline disabled:opacity-40">Previous places</button><button disabled={busy || !catalog.has_more} onClick={() => void load(parent, catalog.page + 1)} className="underline disabled:opacity-40">Next places</button></div>
      </section>
      {saved?.can_update && <form onSubmit={(event) => void save(event)} className="mt-6 text-sm"><p>Area to save: <strong>{choiceLabel}</strong></p><fieldset disabled={busy} className="mt-3 flex flex-col items-start gap-4">{here && ["neighborhood", "locality"].includes(here.kind) && <button type="button" onClick={() => { setChoice(here.id); setChoiceLabel(catalog.path.map((item) => item.label).join(" / ")); }} className="underline">Select this area</button>}<button type="button" onClick={() => { setChoice(null); setChoiceLabel("Unknown"); }} className="underline">Leave area unknown</button><button className="rounded-lg bg-emerald-900 px-4 py-3 text-white">Save provisional area</button></fieldset></form>}
      {!propertyId && catalog.can_manage && childKinds.length > 0 && <form onSubmit={(event) => void create(event)} className="mt-7 text-sm"><fieldset disabled={busy}><legend className="font-semibold">Add a provisional place</legend><label htmlFor="place-kind" className="mt-3 block">Place type</label><select id="place-kind" value={kind} onChange={(event) => setKind(event.target.value as Kind)} className={control}>{childKinds.map((item) => <option key={item} value={item}>{labels[item]}</option>)}</select><label htmlFor="place-label" className="mt-4 block">Place label</label><input id="place-label" value={label} onChange={(event) => setLabel(event.target.value)} minLength={2} maxLength={80} required autoComplete="off" className={control} /><button className="mt-4 rounded-lg bg-emerald-900 px-4 py-3 text-white">Add provisional place</button></fieldset></form>}
    </>}
    {!embedded && <nav className="mt-8 flex flex-col gap-4 text-sm text-emerald-900">{propertyId ? <><Link href={`/landlord/properties/${encodeURIComponent(propertyId)}/review`} className="underline">Review checklist</Link><Link href="/landlord/properties" className="underline">Back to my property drafts</Link></> : <Link href="/account/security" className="underline">Account security</Link>}</nav>}
  </div>;
}
