"use client";

// Decision 215: the photo part of the one-page listing form. Photos upload as soon as they
// are chosen; each is virus-checked before it shows. Same private routes and limits as the
// full photo page.
import Image from "next/image";
import { useCallback, useEffect, useRef, useState } from "react";
import { AccountError, propertyMutation, propertyPhotoUpload, propertyQuery } from "@/lib/auth-api";

type Processing = { status: string; version: number; message: string; preview_available: boolean; retry_available: boolean; width: number | null; height: number | null };
type Photo = { id: string; state: "quarantined" | "removed" | "withdrawn"; version: number; processing: Processing | null };
type Result = { items: Photo[]; current_count: number; limit: number; scanner_configured: boolean };

const CHECKING = ["pending", "running", "retry"];
const MAX_BYTES = 10 * 1024 * 1024;

export function ListingPhotos({ propertyId, disabled, onChanged, onSay, invalid }: { propertyId: string; disabled: boolean; onChanged: () => void; onSay?: (text: string) => void; invalid?: boolean }) {
  const [result, setResult] = useState<Result | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const path = `/${encodeURIComponent(propertyId)}/photos`;

  const load = useCallback(async (signal?: AbortSignal) => {
    try {
      const photos = await propertyQuery<Result>(path, signal);
      if (!signal?.aborted) setResult(photos);
      return photos;
    } catch (failure) {
      if (signal?.aborted) return null;
      if (failure instanceof AccountError && failure.status === 401) window.location.replace("/login");
      setError(failure instanceof Error ? failure.message : "Photos could not be loaded.");
      return null;
    }
  }, [path]);

  useEffect(() => {
    const controller = new AbortController();
    propertyQuery<Result>(path, controller.signal).then(setResult).catch((failure: unknown) => {
      if (controller.signal.aborted) return;
      if (failure instanceof AccountError && failure.status === 401) window.location.replace("/login");
      setError(failure instanceof Error ? failure.message : "Photos could not be loaded.");
    });
    return () => controller.abort();
  }, [path]);

  const checking = result?.items.some((photo) => photo.state === "quarantined" && CHECKING.includes(photo.processing?.status ?? "")) ?? false;
  useEffect(() => {
    if (!checking) return;
    const controller = new AbortController();
    const timer = window.setInterval(() => {
      if (document.hidden) return;
      void load(controller.signal).then((photos) => {
        if (photos && !photos.items.some((photo) => photo.state === "quarantined" && CHECKING.includes(photo.processing?.status ?? ""))) onChanged();
      });
    }, 2000);
    return () => { controller.abort(); window.clearInterval(timer); };
  }, [checking, load, onChanged]);

  async function send(files: File[]) {
    setBusy(true); setError("");
    let added = 0;
    try {
      for (const file of files) {
        if (file.size === 0 || file.size > MAX_BYTES) { setError(`${file.name} is too big. Each photo can be up to 10 MB.`); continue; }
        // A fresh key per photo; the server ignores an exact repeat of the same key.
        await propertyPhotoUpload<Photo>(propertyId, crypto.randomUUID(), file);
        added += 1;
      }
    } catch (failure) {
      if (failure instanceof AccountError && failure.status === 401) window.location.replace("/login");
      setError(failure instanceof Error ? failure.message : "A photo could not be uploaded. Try again.");
    } finally {
      if (input.current) input.current.value = "";
      await load(); setBusy(false); onChanged();
      if (added > 0) onSay?.(added === 1 ? "Photo added. It shows once it is checked." : `${added} photos added. They show once they are checked.`);
    }
  }

  async function act(photo: Photo, action: "remove" | "retry") {
    setBusy(true); setError("");
    try {
      const version = action === "retry" ? photo.processing?.version ?? 0 : photo.version;
      await propertyMutation(`${path}/${encodeURIComponent(photo.id)}/${action}`, { expected_version: version });
      onSay?.(action === "remove" ? "Photo removed." : "Checking the photo again.");
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "That did not work. Try again.");
    } finally { await load(); setBusy(false); onChanged(); }
  }

  const shown = result?.items.filter((photo) => photo.state === "quarantined") ?? [];
  const full = (result?.current_count ?? 0) >= (result?.limit ?? 12);
  return <div className="space-y-3 text-sm">
    {!result ? <p role="status">{error || "Loading photos…"}</p> : <>
      {!result.scanner_configured && <p className="rounded-lg bg-amber-50 p-3">Photo checking is switched off right now, so new photos wait until it is back.</p>}
      <input ref={input} id="listing-photo" type="file" multiple accept="image/jpeg,image/png,image/webp" disabled={disabled || busy || full} className="peer sr-only" aria-invalid={invalid || undefined} aria-describedby={invalid ? "listing-photo-error" : undefined}
        onChange={(event) => { const files = [...(event.target.files ?? [])]; if (files.length) void send(files); }} />
      <label htmlFor="listing-photo" className={`flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed ${invalid ? "border-red-600" : "border-sky-300"} bg-sky-50 px-3 py-4 text-center font-medium text-sky-900 peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 ${disabled || busy || full ? "opacity-50" : ""}`}>
        <span>{busy ? "Uploading…" : full ? "Photo limit reached" : "Add photos"}</span>
        <span className="mt-0.5 text-xs font-normal text-sky-800">JPEG, PNG or WebP, up to 10 MB each</span>
      </label>
      {invalid && <p id="listing-photo-error" className="text-xs font-medium text-red-700">Add at least one photo.</p>}
      <p className="text-xs text-stone-600">Show the rooms and the outside. Do not include people or documents.</p>
      {error && <p role="alert" className="text-red-900">{error}</p>}
      {shown.length > 0 && <ul aria-label="Your photos" className="grid grid-cols-3 gap-2">{shown.map((photo, index) => {
        const ready = photo.processing?.preview_available && photo.processing.width && photo.processing.height;
        const waiting = CHECKING.includes(photo.processing?.status ?? "");
        return <li key={photo.id} className="min-w-0 rounded-lg border border-stone-200 p-1 text-xs">
          {ready ? <Image unoptimized src={`/api/v1/landlord/properties/${encodeURIComponent(propertyId)}/photos/${encodeURIComponent(photo.id)}/preview`} alt={`Photo ${index + 1}`} width={photo.processing!.width!} height={photo.processing!.height!} referrerPolicy="no-referrer" className="aspect-square w-full rounded object-cover" />
            : <p className="flex aspect-square items-center justify-center rounded bg-stone-100 p-1 text-center" data-testid={`photo-state-${index + 1}`}>{waiting ? "Checking…" : photo.processing?.message ?? "Waiting"}</p>}
          <div className="mt-1 flex flex-wrap gap-x-2">
            {!disabled && result.scanner_configured && photo.processing?.retry_available && <button type="button" disabled={busy} onClick={() => void act(photo, "retry")} aria-label={`Try photo ${index + 1} again`} className="text-emerald-900 underline">Retry</button>}
            {!disabled && <button type="button" disabled={busy} onClick={() => void act(photo, "remove")} aria-label={`Remove photo ${index + 1}`} className="text-red-900 underline">Remove</button>}
          </div>
        </li>;
      })}</ul>}
    </>}
  </div>;
}
