"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { AccountError, accountMutation, propertyMutation, visitPhotoUpload } from "@/lib/auth-api";

type Photo = { id: string; version: number; state: string; consent_version: number; byte_size: number; document_format: string; scan_state: string; preparation_state: string; can_remove: boolean };
type Collection = { version: number; visit_version: number; policy_version: number; effective_state: string;
  starts_at: string | null; ends_at: string | null; deadline: string | null; server_time: string;
  can_permit: boolean; can_withdraw: boolean; can_upload: boolean; synthetic_mode: boolean; items: Photo[] };

export function VisitPhotosView({ propertyId, ownerView = false }: { propertyId: string; ownerView?: boolean }) {
  const [view, setView] = useState<Collection | null>(null);
  const [busy, setBusy] = useState(true);
  const [agree, setAgree] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const generation = useRef(0);
  const input = useRef<HTMLInputElement>(null);
  const pending = useRef<{ id: string; version: number } | null>(null);
  const ownerPath = `/${encodeURIComponent(propertyId)}/visit-photo-consent`;
  const staffPath = `visit-photos/${encodeURIComponent(propertyId)}`;
  const url = ownerView ? `/api/v1/landlord/properties${ownerPath}` : `/api/v1/auth/${staffPath}`;
  const reset = useCallback(() => { setAgree(false); setFile(null); if (input.current) input.current.value = ""; }, []);
  const clear = useCallback(() => { generation.current++; setView(null); reset(); setNotice(""); pending.current = null; }, [reset]);
  const load = useCallback(async (signal?: AbortSignal) => {
    const current = ++generation.current; setBusy(true); setView(null); reset(); setNotice("");
    try {
      const response = await fetch(url, { cache: "no-store", credentials: "same-origin", signal });
      const body = await response.json();
      if (!response.ok) throw new AccountError(response.status, body.detail ?? "Visit-photo details are unavailable.");
      if (signal?.aborted || current !== generation.current) return;
      setView(body as Collection); setError("");
    } catch (failure) {
      if (signal?.aborted || current !== generation.current) return;
      if (failure instanceof AccountError && failure.status === 401) window.location.replace("/login");
      setError(failure instanceof Error ? failure.message : "Reload visit-photo details before continuing.");
    } finally { if (!signal?.aborted && current === generation.current) setBusy(false); }
  }, [reset, url]);
  useEffect(() => {
    const controller = new AbortController();
    const refresh = () => { if (!document.hidden) void load(controller.signal); };
    const visibility = () => { clear(); if (!document.hidden) refresh(); };
    refresh(); window.addEventListener("focus", refresh); window.addEventListener("pageshow", refresh); window.addEventListener("pagehide", clear); document.addEventListener("visibilitychange", visibility);
    return () => { controller.abort(); clear(); window.removeEventListener("focus", refresh); window.removeEventListener("pageshow", refresh); window.removeEventListener("pagehide", clear); document.removeEventListener("visibilitychange", visibility); };
  }, [clear, load]);
  useEffect(() => {
    if (!view || !view.deadline) return;
    const timestamp = new Date(view.server_time).getTime();
    const boundaries = [view.deadline, view.starts_at].filter((value): value is string => value !== null).map(value => new Date(value).getTime()).filter(value => value > timestamp);
    if (!boundaries.length) return;
    const timer = window.setTimeout(() => { clear(); void load(); }, Math.min(Math.min(...boundaries) - timestamp, 2_147_000_000));
    return () => window.clearTimeout(timer);
  }, [view, clear, load]);
  async function act(action: "permitted" | "withdrawn" | "upload" | "remove", photo?: Photo) {
    if (!view || busy || (action === "permitted" && !agree) || (action === "upload" && (!file || !agree))) return;
    const current = ++generation.current; setBusy(true); setError(""); setNotice("");
    try {
      if (action === "upload") {
        if (!pending.current || pending.current.version !== view.version) pending.current = { id: crypto.randomUUID(), version: view.version };
        await visitPhotoUpload<Photo>(propertyId, view.version, pending.current.id, file!);
        if (current !== generation.current) return;
        pending.current = null;
        await load(); return;
      }
      const result = action === "remove" ? await accountMutation<Collection>(`${staffPath}/${encodeURIComponent(photo!.id)}/remove`, { expected_version: photo!.version })
        : await propertyMutation<Collection>(ownerPath, { expected_version: view.version, expected_visit_version: view.visit_version, expected_policy_version: view.policy_version, action, acknowledgement: action === "permitted" && agree });
      if (current !== generation.current) return;
      setView(result); reset(); setNotice("Photo decision recorded. No visit or verification check has been completed.");
    } catch (failure) {
      if (current !== generation.current) return;
      setView(null); reset();
      if (failure instanceof AccountError && failure.status === 401) window.location.replace("/login");
      setError(`${failure instanceof Error ? failure.message : "The result is uncertain."} Reload visit-photo details to check whether the action was recorded before trying again.`);
    } finally { if (current === generation.current) setBusy(false); }
  }
  const button = "rounded-lg border border-stone-300 px-4 py-3 text-sm disabled:opacity-50";
  const date = (value: string) => new Date(value).toLocaleString("en-NG", { timeZoneName: "short" });
  return <div className="min-w-0 break-words"><h1 className="text-2xl font-semibold">Private visit photographs</h1>
    <p className="mt-4 text-sm">Appointment consent covers time only. Photographs need separate owner permission for the exact appointment. This grants no entry, address/contact disclosure, people or identity-document photography, or file viewing access.</p>
    {error && <p role="alert" className="mt-4 text-sm text-red-900">{error}</p>}{notice && <p role="status" className="mt-4 text-sm text-emerald-900">{notice}</p>}
    <button className={`mt-5 ${button}`} disabled={busy} onClick={() => void load()}>Reload visit-photo details</button>
    {!view ? <p role="status" className="mt-5">{busy ? "Loading visit-photo details…" : "Reload before continuing."}</p> : <>
      <p className="mt-5 rounded-lg bg-amber-50 p-4 text-sm">{view.synthetic_mode ? "Generated test images only. Real collection remains disabled." : "Visit-photo collection is disabled pending approved operating arrangements."} Files remain in private quarantine. Scan receipts do not grant previews or completed visit findings.</p>
      <section aria-label="Visit-photo permission" className="mt-5 space-y-3 rounded-lg border p-4 text-sm"><p data-testid="visit-photo-consent">{view.effective_state.replaceAll("_", " ")} · Permission version {view.version}</p><p>Appointment version {view.visit_version}</p>{view.starts_at && view.ends_at && <p>Exact agreed time: {date(view.starts_at)} to {date(view.ends_at)}</p>}<p>Photographs alone cannot establish attendance, ownership, authority or a passed check.</p></section>
      {view.can_permit && <div className="mt-5 space-y-4 text-sm"><label className="flex items-start gap-3"><input type="checkbox" checked={agree} disabled={busy} onChange={event => setAgree(event.target.checked)} className="mt-1" />I separately permit private visit photographs for this exact agreed appointment</label><button className={button} disabled={busy || !agree} onClick={() => void act("permitted")}>Permit private visit photographs</button></div>}
      {view.can_withdraw && <button className={`mt-5 ${button}`} disabled={busy} onClick={() => void act("withdrawn")}>Withdraw photo permission</button>}
      {!ownerView && view.can_upload && <form className="mt-6" onSubmit={event => { event.preventDefault(); void act("upload"); }}><fieldset disabled={busy} className="space-y-4 text-sm"><legend className="font-semibold">Submit a generated visit photograph</legend><label className="block">Generated test image<input ref={input} className="mt-2 block w-full rounded-lg border p-3" type="file" accept="image/jpeg,image/png,image/webp" required onChange={event => { setFile(event.target.files?.[0] ?? null); setAgree(false); }} /></label><p>JPEG, PNG or WebP; at most 10 MiB. Exclude people, personal documents and contact details.</p><label className="flex items-start gap-3"><input type="checkbox" required checked={agree} onChange={event => setAgree(event.target.checked)} className="mt-1" />I am submitting a generated test photograph for this exact agreed visit and separate owner permission</label><button className={button} disabled={!file || !agree}>Upload to private quarantine</button></fieldset></form>}
      {!ownerView && !view.can_upload && <p className="mt-5 text-sm">Upload requires a current duty, separate permission, remaining capacity and the agreed visit window. Reload when the window starts.</p>}
      <section aria-label="Retained visit-photo records" className="mt-6 space-y-3 text-sm"><h2 className="font-semibold">Retained photo records</h2>{!view.items.length && <p>No visit photographs recorded.</p>}{view.items.map((photo, index) => <article key={photo.id} className="rounded-lg border p-4" data-testid="visit-photo-record"><p>Photograph {index + 1}: {photo.state} · Version {photo.version}</p><p>{photo.document_format} · {photo.byte_size.toLocaleString()} bytes · Permission {photo.consent_version}</p><p>Scan status: {photo.scan_state.replaceAll("_", " ")}. Viewing unavailable here.</p><p>Preparation status: {photo.preparation_state.replaceAll("_", " ")}. Prepared images remain private. Separate temporary staff access is required for review.</p>{photo.can_remove && <button className={`mt-3 ${button}`} disabled={busy} onClick={() => void act("remove", photo)}>Remove photo selection {index + 1}</button>}</article>)}</section>
    </>}
    {!ownerView && <Link href={`/account/visit-photo-review/${encodeURIComponent(propertyId)}`} className="mt-6 block text-sm text-emerald-900 underline">Request temporary visit-photo review</Link>}
    <Link href={ownerView ? `/landlord/properties/${encodeURIComponent(propertyId)}/field-visit` : `/account/field-visits/${encodeURIComponent(propertyId)}`} className="mt-8 inline-block text-sm text-emerald-900 underline">Back to visit appointment</Link>
  </div>;
}
