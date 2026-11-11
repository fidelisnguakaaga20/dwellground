"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { AccountError, currentAccount, propertyMutation, propertyQuery } from "@/lib/auth-api";

type Fields = { label: string; property_type: string; bedrooms: string; bathrooms: string; furnishing: string; area_description: string; description: string; private_address: string };
type Draft = { id: string; label: string; state: "draft" | "archived"; version: number; property_type: string | null; bedrooms: number | null; bathrooms: number | null; furnishing: string | null; area_description: string | null; description: string | null; private_address: string | null };
type Summary = Pick<Draft, "id" | "label" | "state" | "version">;
type DraftPage = { items: Summary[]; page: number; page_size: number; has_more: boolean };
const empty: Fields = { label: "", property_type: "", bedrooms: "", bathrooms: "", furnishing: "", area_description: "", description: "", private_address: "" };
const inputClass = "mt-2 w-full rounded-lg border border-stone-300 px-3 py-3 disabled:bg-stone-50";

function fieldsFor(draft: Draft): Fields {
  return Object.fromEntries(Object.keys(empty).map((key) => [key, String(draft[key as keyof Draft] ?? "")])) as Fields;
}

export function PropertyDraftsView() {
  const [list, setList] = useState<DraftPage | null>(null);
  const [selected, setSelected] = useState<Draft | null>(null);
  const [editing, setEditing] = useState(false);
  const [fields, setFields] = useState<Fields>(empty);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(true);
  const generation = useRef(0);
  const owner = useRef("");
  const requestId = useRef<string | null>(null);
  const clearPrivate = useCallback(() => { generation.current++; setList(null); setSelected(null); setFields(empty); setEditing(false); requestId.current = null; }, []);

  useEffect(() => {
    const controller = new AbortController();
    const load = async () => {
      const current = generation.current;
      try {
        const account = await currentAccount(controller.signal);
        const data = await propertyQuery<DraftPage>("", controller.signal);
        if (controller.signal.aborted || current !== generation.current) return;
        if (owner.current && owner.current !== account.id) { setSelected(null); setFields(empty); setEditing(false); requestId.current = null; }
        owner.current = account.id;
        setList(data); setError("");
      } catch (failure) {
        if (controller.signal.aborted || current !== generation.current) return;
        clearPrivate();
        if (failure instanceof AccountError && failure.status === 401) window.location.replace("/login");
        setError(failure instanceof Error ? failure.message : "Unable to load your drafts. Reload to try again.");
      } finally { if (!controller.signal.aborted) setBusy(false); }
    };
    void load();
    window.addEventListener("focus", load);
    window.addEventListener("pageshow", load);
    window.addEventListener("pagehide", clearPrivate);
    return () => { controller.abort(); window.removeEventListener("focus", load); window.removeEventListener("pageshow", load); window.removeEventListener("pagehide", clearPrivate); };
  }, [clearPrivate]);

  async function reload(page = 1) {
    const current = generation.current;
    setBusy(true); setError("");
    try { const data = await propertyQuery<DraftPage>(`?page=${page}&page_size=20`); if (current === generation.current) setList(data); }
    catch (failure) { clearPrivate(); setError(failure instanceof Error ? failure.message : "Unable to load drafts."); }
    finally { setBusy(false); }
  }

  async function open(id: string) {
    const current = generation.current;
    setBusy(true); setError(""); setNotice("");
    try {
      const draft = await propertyQuery<Draft>(`/${id}`);
      if (current !== generation.current) return;
      setSelected(draft); setFields(fieldsFor(draft)); setEditing(true); requestId.current = null;
    } catch (failure) { setSelected(null); setFields(empty); setEditing(false); setError(failure instanceof Error ? failure.message : "Unable to load this draft."); }
    finally { setBusy(false); }
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError(""); setNotice("");
    const current = generation.current;
    const payload = { ...fields, property_type: fields.property_type || null, furnishing: fields.furnishing || null, bedrooms: fields.bedrooms === "" ? null : Number(fields.bedrooms), bathrooms: fields.bathrooms === "" ? null : Number(fields.bathrooms) };
    try {
      if (!selected && !requestId.current) requestId.current = crypto.randomUUID();
      const draft = await propertyMutation<Draft>(selected ? `/${selected.id}` : "", selected ? { ...payload, expected_version: selected.version } : { ...payload, request_id: requestId.current });
      if (current !== generation.current) return;
      setSelected(draft); setFields(fieldsFor(draft)); requestId.current = null;
      setNotice("Private draft saved. It is not published.");
      await reload();
    } catch (failure) {
      if (current === generation.current) {
        if (failure instanceof AccountError && [401, 403].includes(failure.status)) clearPrivate();
        setError(failure instanceof Error ? failure.message : "Unable to save. Retry the same draft or reload the list.");
      }
    } finally { setBusy(false); }
  }

  async function archive() {
    if (!selected) return;
    const current = generation.current;
    setBusy(true); setError(""); setNotice("");
    try {
      const draft = await propertyMutation<Draft>(`/${selected.id}/archive`, { expected_version: selected.version });
      if (current !== generation.current) return;
      setSelected(draft); setNotice("Draft archived. Its record is retained privately."); await reload();
    } catch (failure) {
      if (failure instanceof AccountError && [401, 403].includes(failure.status)) clearPrivate();
      setError(failure instanceof Error ? failure.message : "Unable to archive this draft.");
    } finally { setBusy(false); }
  }

  function field(name: keyof Fields, value: string) { setFields((previous) => ({ ...previous, [name]: value })); }
  const readOnly = selected?.state === "archived";

  return <>
    <h1 className="text-2xl font-semibold">My property drafts</h1>
    <p className="mt-4 text-sm leading-relaxed">Prepare a private record for each physical unit. Drafts cannot appear in rental search. Use synthetic property details only in this local prototype.</p>
    {error && <p role="alert" className="mt-4 text-sm text-red-900">{error}</p>}
    {notice && <p role="status" className="mt-4 text-sm text-emerald-900">{notice}</p>}
    {!list ? <div className="mt-6"><p role="status">{busy ? "Loading drafts…" : "Drafts unavailable."}</p>{!busy && <><button onClick={() => void reload()} className="mt-4 text-sm underline">Reload drafts</button><Link href="/account/landlord" className="mt-4 block text-sm text-emerald-900 underline">Landlord setup</Link></>}</div> : <>
      <button disabled={busy} onClick={() => { setSelected(null); setFields(empty); setEditing(true); setError(""); setNotice(""); requestId.current = null; }} className="mt-6 rounded-lg bg-emerald-900 px-4 py-3 text-sm text-white disabled:opacity-50">New property draft</button>
      {list.items.length === 0 && <p className="mt-5 text-sm">You have no property drafts yet.</p>}
      <ul aria-label="My property drafts" className="mt-5 space-y-3">{list.items.map((draft) => <li key={draft.id} className="rounded-lg border border-stone-200 p-4"><p className="break-words font-medium">{draft.label}</p><p className="mt-1 text-sm">{draft.state === "draft" ? "Private draft" : "Archived"} · Version {draft.version}</p><button disabled={busy} onClick={() => void open(draft.id)} className="mt-3 text-sm text-emerald-900 underline disabled:opacity-50">Open draft</button></li>)}</ul>
      <div className="mt-4 flex gap-4 text-sm"><button disabled={busy || list.page <= 1} onClick={() => void reload(list.page - 1)} className="underline disabled:opacity-40">Previous drafts</button><button disabled={busy || !list.has_more} onClick={() => void reload(list.page + 1)} className="underline disabled:opacity-40">Next drafts</button></div>
      {editing && <section className="mt-8 border-t border-stone-200 pt-6" aria-label="Draft editor">
        <h2 className="text-xl font-semibold">{selected ? (readOnly ? "Archived property draft" : "Edit property draft") : "New property draft"}</h2>
        {selected && <><p className="mt-2 break-all text-xs text-stone-600">Reference: {selected.id} · Version {selected.version}</p><button disabled={busy} onClick={() => void open(selected.id)} className="mt-3 text-sm underline">Reload selected draft</button></>}
        {selected && <Link href={`/landlord/properties/${selected.id}/costs`} className="mt-4 block text-sm text-emerald-900 underline">Rental terms and costs</Link>}
        {selected && <Link href={`/landlord/properties/${selected.id}/photos`} className="mt-4 block text-sm text-emerald-900 underline">Property photos</Link>}
        {selected && <Link href={`/landlord/properties/${selected.id}/availability`} className="mt-4 block text-sm text-emerald-900 underline">Rental availability</Link>}
        {selected && <Link href={`/landlord/properties/${selected.id}/review`} className="mt-4 block text-sm text-emerald-900 underline">Review checklist</Link>}
        {selected && <Link href={`/landlord/properties/${selected.id}/evidence`} className="mt-4 block text-sm text-emerald-900 underline">Evidence status</Link>}
        {selected && <Link href={`/landlord/properties/${selected.id}/details`} className="mt-4 block text-sm text-emerald-900 underline">Amenities and sharing choices</Link>}
        {selected && <Link href={`/landlord/properties/${selected.id}/location`} className="mt-4 block text-sm text-emerald-900 underline">Property area</Link>}
        <form onSubmit={(event) => void save(event)} className="mt-5 space-y-5" aria-busy={busy}>
          <fieldset disabled={busy || readOnly} className="space-y-5">
            <div><label htmlFor="draft-label" className="block text-sm font-medium">Draft label</label><input id="draft-label" required minLength={2} maxLength={100} value={fields.label} onChange={(e) => field("label", e.target.value)} className={inputClass} /></div>
            <div><label htmlFor="draft-type" className="block text-sm font-medium">Property type</label><select id="draft-type" value={fields.property_type} onChange={(e) => field("property_type", e.target.value)} className={inputClass}><option value="">Unknown</option><option value="self_contained">Self-contained</option><option value="flat">Flat</option><option value="house">House</option></select></div>
            <div className="grid grid-cols-2 gap-4">{(["bedrooms", "bathrooms"] as const).map((name) => <div key={name}><label htmlFor={`draft-${name}`} className="block text-sm font-medium">{name === "bedrooms" ? "Bedrooms" : "Bathrooms"}</label><input id={`draft-${name}`} type="number" min={0} max={50} step={1} placeholder="Unknown" value={fields[name]} onChange={(e) => field(name, e.target.value)} className={inputClass} /></div>)}</div>
            <div><label htmlFor="draft-furnishing" className="block text-sm font-medium">Furnishing</label><select id="draft-furnishing" value={fields.furnishing} onChange={(e) => field("furnishing", e.target.value)} className={inputClass}><option value="">Unknown</option><option value="unfurnished">Unfurnished</option><option value="semi_furnished">Semi-furnished</option><option value="furnished">Furnished</option></select></div>
            <div><label htmlFor="draft-area" className="block text-sm font-medium">Area description</label><input id="draft-area" maxLength={200} value={fields.area_description} onChange={(e) => field("area_description", e.target.value)} className={inputClass} /><p className="mt-1 text-xs text-stone-600">Draft text only; approved coverage has not been selected.</p></div>
            <div><label htmlFor="draft-description" className="block text-sm font-medium">Property description</label><textarea id="draft-description" maxLength={2000} rows={4} value={fields.description} onChange={(e) => field("description", e.target.value)} className={inputClass} /></div>
            <div><label htmlFor="draft-address" className="block text-sm font-medium">Private exact address</label><textarea id="draft-address" autoComplete="off" maxLength={500} rows={3} value={fields.private_address} onChange={(e) => field("private_address", e.target.value)} className={inputClass} /><p className="mt-1 text-xs text-stone-600">Restricted to your own draft workspace. Enter a fictional address for testing.</p></div>
          </fieldset>
          {!readOnly && <button disabled={busy} className="rounded-lg bg-emerald-900 px-5 py-3 text-sm text-white disabled:opacity-50">{busy ? "Saving…" : "Save private draft"}</button>}
        </form>
        {selected && !readOnly && <button disabled={busy} onClick={() => void archive()} className="mt-5 text-sm text-red-900 underline disabled:opacity-40">Archive draft</button>}
        {readOnly && <p className="mt-4 text-sm">Archived records are retained and cannot be edited or published here.</p>}
      </section>}
    </>}
    <Link href="/account" className="mt-8 inline-block text-sm text-emerald-900 underline">Back to account</Link>
  </>;
}
