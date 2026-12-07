"use client";

import Link from "next/link";
import Image from "next/image";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { AccountError, propertyMutation, propertyPhotoUpload, propertyQuery } from "@/lib/auth-api";

type Processing = { status: string; version: number; attempts: number; message: string; preview_available: boolean; retry_available: boolean; width: number | null; height: number | null };
type Photo = { id: string; state: "quarantined" | "removed" | "withdrawn"; version: number; byte_size: number; width: number; height: number; image_format: string; processing: Processing | null };
type Result = { items: Photo[]; current_count: number; limit: 12; scanner_configured: boolean };
type Parent = { label: string; state: "draft" | "archived" };

export function PropertyPhotosView({ propertyId, embedded = false }: { propertyId: string; embedded?: boolean }) {
  const [parent, setParent] = useState<Parent | null>(null);
  const [result, setResult] = useState<Result | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const retryKey = useRef<string | null>(null);
  const generation = useRef(0);
  const path = `/${encodeURIComponent(propertyId)}`;
  const activeJobs = result?.items.some((photo) => ["pending", "running", "retry"].includes(photo.processing?.status ?? "")) ?? false;

  function clearFile() {
    setFile(null); retryKey.current = null;
    if (input.current) input.current.value = "";
  }

  useEffect(() => {
    const controller = new AbortController();
    let initialLoad = true;
    const clear = () => { generation.current++; setParent(null); setResult(null); clearFile(); setNotice(""); };
    const load = async () => {
      const current = generation.current;
      try {
        const [property, photos] = await Promise.all([propertyQuery<Parent>(path, controller.signal), propertyQuery<Result>(`${path}/photos`, controller.signal)]);
        if (controller.signal.aborted || current !== generation.current) return;
        setParent(property); setResult(photos); setError("");
      } catch (failure) {
        if (controller.signal.aborted || current !== generation.current) return;
        clear();
        if (failure instanceof AccountError && failure.status === 401) window.location.replace("/login");
        setError(failure instanceof Error ? failure.message : "Unable to load photos.");
      } finally { if (!controller.signal.aborted && initialLoad) { initialLoad = false; setBusy(false); } }
    };
    void load();
    window.addEventListener("pageshow", load); window.addEventListener("focus", load); window.addEventListener("pagehide", clear);
    return () => { controller.abort(); window.removeEventListener("pageshow", load); window.removeEventListener("focus", load); window.removeEventListener("pagehide", clear); };
  }, [path]);

  useEffect(() => {
    if (!activeJobs || busy) return;
    const controller = new AbortController();
    let pending = false;
    const poll = async () => {
      if (pending || document.hidden) return;
      pending = true;
      const current = generation.current;
      try {
        const [property, photos] = await Promise.all([propertyQuery<Parent>(path, controller.signal), propertyQuery<Result>(`${path}/photos`, controller.signal)]);
        if (!controller.signal.aborted && current === generation.current) { setParent(property); setResult(photos); }
      } catch (failure) {
        if (controller.signal.aborted || current !== generation.current) return;
        if (failure instanceof AccountError && [401, 403, 404].includes(failure.status)) {
          generation.current++; setParent(null); setResult(null); clearFile(); setNotice("");
          setError("Access changed. Reload to check your account and draft.");
        }
      } finally { pending = false; }
    };
    const timer = window.setInterval(() => void poll(), 2000);
    return () => { controller.abort(); window.clearInterval(timer); };
  }, [path, activeJobs, busy]);

  async function refresh() {
    const current = generation.current;
    const [property, photos] = await Promise.all([propertyQuery<Parent>(path), propertyQuery<Result>(`${path}/photos`)]);
    if (current === generation.current) { setParent(property); setResult(photos); }
  }

  function failed(failure: unknown) {
    if (failure instanceof AccountError && [401, 403, 404].includes(failure.status)) {
      generation.current++; setParent(null); setResult(null); clearFile();
    }
    setError(failure instanceof Error ? failure.message : "The request was interrupted. Reload to check the saved photos.");
  }

  async function upload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); if (!file) return;
    setBusy(true); setError(""); setNotice("");
    const current = generation.current;
    retryKey.current ??= crypto.randomUUID();
    try {
      await propertyPhotoUpload<Photo>(propertyId, retryKey.current, file);
      if (current !== generation.current) return;
      clearFile(); await refresh();
      if (current === generation.current) setNotice("Photo saved in private quarantine. A private preview requires successful scanning.");
    } catch (failure) { if (current === generation.current) failed(failure); }
    finally { setBusy(false); }
  }

  async function remove(photo: Photo) {
    setBusy(true); setError(""); setNotice("");
    const current = generation.current;
    try {
      await propertyMutation<Photo>(`${path}/photos/${photo.id}/remove`, { expected_version: photo.version });
      if (current !== generation.current) return;
      await refresh();
      if (current === generation.current) setNotice("Photo removed from this draft. Private retention still applies.");
    } catch (failure) { if (current === generation.current) failed(failure); }
    finally { setBusy(false); }
  }

  async function retry(photo: Photo) {
    if (!photo.processing) return;
    setBusy(true); setError(""); setNotice("");
    const current = generation.current;
    try {
      await propertyMutation<Photo>(`${path}/photos/${photo.id}/retry`, { expected_version: photo.processing.version });
      if (current !== generation.current) return;
      await refresh();
      if (current === generation.current) setNotice("Photo queued for another processing attempt.");
    } catch (failure) { if (current === generation.current) failed(failure); }
    finally { setBusy(false); }
  }

  const archived = parent?.state === "archived";
  return <>
    {!embedded && <><h1 className="text-2xl font-semibold">Property photos</h1>
    <p className="mt-4 text-sm leading-relaxed">Private photos for {parent?.label ?? "your property"}. Private previews appear only after successful scanning and safe processing. Originals are never opened, and no public links are provided.</p></>}
    {error && <p role="alert" className="mt-4 text-sm text-red-900">{error}</p>}
    {notice && <p role="status" className="mt-4 text-sm text-emerald-900">{notice}</p>}
    <button disabled={busy} onClick={async () => { setBusy(true); setError(""); try { await refresh(); } catch (failure) { failed(failure); } finally { setBusy(false); } }} className="mt-5 text-sm text-emerald-900 underline disabled:opacity-50">Reload saved photos</button>
    {!parent || !result ? <p role="status" className="mt-5">{busy ? "Loading photos…" : "Photos unavailable."}</p> : <>
      <p data-testid="photo-count" className="mt-5 text-sm">{result.current_count} of {result.limit} current photos</p>
      {!result.scanner_configured && <p className="mt-4 rounded-lg bg-stone-50 p-3 text-sm">Photo processing is waiting for scanner setup. Uploads remain private; previews cannot be created yet.</p>}
      {archived ? <p className="mt-4 text-sm">This property is archived. Photo records are read-only.</p> : <form onSubmit={(event) => void upload(event)} className="mt-6 space-y-4" aria-busy={busy}>
        <label htmlFor="property-photo" className="block text-sm font-medium">Choose a photo</label>
        <input ref={input} id="property-photo" type="file" required accept="image/jpeg,image/png,image/webp" disabled={busy || result.current_count >= result.limit} className="block w-full min-w-0 max-w-full rounded-lg border border-stone-300 p-3 text-sm disabled:opacity-50" onChange={(event) => {
          const selected = event.target.files?.[0] ?? null; retryKey.current = null; setError(""); setNotice("");
          if (selected && (selected.size === 0 || selected.size > 10 * 1024 * 1024)) { clearFile(); setError("Choose an image of at most 10 MiB."); }
          else setFile(selected);
        }} />
        <p className="text-sm leading-relaxed">JPEG, PNG or WebP. Maximum 10 MiB, 24 million pixels and 12,000 pixels on either side. Still images only. Do not upload identity documents, real addresses or people.</p>
        <button disabled={busy || !file || result.current_count >= result.limit} className="rounded-lg bg-emerald-900 px-5 py-3 text-sm text-white disabled:opacity-50">{busy ? "Working…" : "Upload to private quarantine"}</button>
      </form>}
      <ol aria-label="Saved photo records" className="mt-7 space-y-4">{result.items.map((photo, index) => <li key={photo.id} className="min-w-0 rounded-lg border border-stone-200 p-4 text-sm">
        <p className="font-semibold">Photo {index + 1} — {photo.state === "quarantined" ? "Quarantined" : photo.state === "removed" ? "Removed" : "Withdrawn"}</p>
        <p className="mt-2">{photo.image_format}, {photo.width} × {photo.height} pixels, {photo.byte_size.toLocaleString()} bytes</p>
        {photo.processing && <p className="mt-2" data-testid={`processing-${index + 1}`}>{photo.processing.message}</p>}
        {photo.processing?.preview_available && photo.processing.width && photo.processing.height && <Image unoptimized src={`/api/v1/landlord/properties/${encodeURIComponent(propertyId)}/photos/${encodeURIComponent(photo.id)}/preview`} alt={`Private preview of photo ${index + 1}`} width={photo.processing.width} height={photo.processing.height} referrerPolicy="no-referrer" className="mt-3 h-auto max-h-80 w-auto max-w-full rounded-lg object-contain" onError={() => setError("Private preview unavailable. Reload to check access and processing status.")} />}
        {!archived && result.scanner_configured && photo.processing?.retry_available && <button disabled={busy} onClick={() => void retry(photo)} className="mt-3 mr-4 text-emerald-900 underline disabled:opacity-50" aria-label={`Retry photo ${index + 1}`}>Retry processing</button>}
        {!archived && photo.state === "quarantined" && <button disabled={busy} onClick={() => void remove(photo)} className="mt-3 text-red-900 underline disabled:opacity-50" aria-label={`Remove photo ${index + 1}`}>Remove photo</button>}
      </li>)}</ol>
      {result.items.length === 0 && <p className="mt-5 text-sm">No photos uploaded yet.</p>}
      <p className="mt-6 text-sm leading-relaxed">Removing a photo does not erase retained originals. Each property allows 24 uploads in total, and each owner up to 240 MiB of kept photos. Quarantined or removed photos do not verify a property or approve publication.</p>
    </>}
    {!embedded && <Link href="/landlord/properties" className="mt-8 inline-block text-sm text-emerald-900 underline">Back to my property drafts</Link>}
  </>;
}
