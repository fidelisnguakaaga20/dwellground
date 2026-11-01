"use client";

import Link from "next/link";
import Image from "next/image";
import { useCallback, useEffect, useRef, useState } from "react";
import { AccountError, accountMutation } from "@/lib/auth-api";

type Category = "photo_review" | "identity" | "letting_authority";
type Choices = { items: { id: string; page: number }[]; context_digest: string };
type Grant = { id: string; expires_at: string; server_time: string };
const categories: Record<Category, string> = { photo_review: "Property photos", identity: "Identity evidence", letting_authority: "Letting authority evidence" };

async function timedGrant(path: string, payload: unknown) {
  const started = performance.now();
  const grant = await accountMutation<Grant>(path, payload);
  return { grant, remaining: new Date(grant.expires_at).getTime() - new Date(grant.server_time).getTime() - (performance.now() - started) };
}

export function EvidenceReviewView({ propertyId, visitPhotos = false }: { propertyId: string; visitPhotos?: boolean }) {
  const apiRoot = visitPhotos ? "visit-photo-access" : "evidence-access";
  const [category, setCategory] = useState<Category>("photo_review");
  const [choices, setChoices] = useState<Choices | null>(null);
  const [image, setImage] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const generation = useRef(0);
  const active = useRef<{ grant: string; url: string | null; timer: number | null } | null>(null);
  const controller = useRef<AbortController | null>(null);

  const close = useCallback(() => {
    generation.current++;
    controller.current?.abort();
    controller.current = null;
    const previous = active.current;
    active.current = null;
    if (previous?.url) URL.revokeObjectURL(previous.url);
    if (previous?.timer) window.clearTimeout(previous.timer);
    // Best effort online revocation; the server deadline remains authoritative.
    const revoked = previous ? accountMutation(`${apiRoot}/grants/${previous.grant}/revoke`, {}).then(() => true).catch(() => false) : Promise.resolve(true);
    setImage(null); setBusy(false); setNotice("");
    return revoked;
  }, [apiRoot]);

  const load = useCallback(async () => {
    close(); setChoices(null); setError(""); setBusy(true);
    const revision = generation.current;
    const request = new AbortController(); controller.current = request;
    try {
      const response = await fetch(`/api/v1/auth/${apiRoot}/${encodeURIComponent(propertyId)}${visitPhotos ? "" : `/${category}`}`, { cache: "no-store", credentials: "same-origin", signal: request.signal });
      const body = await response.json();
      if (!response.ok) throw new AccountError(response.status, body.detail ?? "Review access is unavailable.");
      if (revision === generation.current && !document.hidden) setChoices(body);
    } catch (failure) {
      if (revision !== generation.current || request.signal.aborted) return;
      if (failure instanceof AccountError && failure.status === 401) window.location.replace("/login");
      setError(failure instanceof Error ? failure.message : "Unable to load review access. Reload to check again.");
    } finally { if (revision === generation.current) setBusy(false); }
  }, [apiRoot, category, close, propertyId, visitPhotos]);

  useEffect(() => {
    const hide = () => { close(); setChoices(null); setError(""); };
    const visibility = () => { if (document.hidden) hide(); else void load(); };
    const refresh = () => { if (!document.hidden) void load(); };
    refresh();
    document.addEventListener("visibilitychange", visibility);
    window.addEventListener("pagehide", hide); window.addEventListener("pageshow", refresh); window.addEventListener("focus", refresh);
    return () => { close(); document.removeEventListener("visibilitychange", visibility); window.removeEventListener("pagehide", hide); window.removeEventListener("pageshow", refresh); window.removeEventListener("focus", refresh); };
  }, [close, load]);

  async function view(id: string) {
    if (!choices || busy) return;
    close(); setBusy(true); setError("");
    const revision = generation.current;
    const request = new AbortController(); controller.current = request;
    try {
      const { grant, remaining } = await timedGrant(`${apiRoot}/${encodeURIComponent(propertyId)}${visitPhotos ? "" : `/${category}`}/grants`, { resource_id: id, expected_context: choices.context_digest });
      if (revision !== generation.current || document.hidden) {
        void accountMutation(`${apiRoot}/grants/${grant.id}/revoke`, {}).catch(() => {}); return;
      }
      if (remaining <= 0) throw new Error("Temporary access expired. Reload before requesting another image.");
      active.current = { grant: grant.id, url: null, timer: window.setTimeout(() => { close(); setChoices(null); setError("Temporary viewing ended. Reload to request access again."); }, remaining) };
      const tokenResponse = await fetch("/api/v1/auth/csrf", { cache: "no-store", credentials: "same-origin", signal: request.signal });
      if (!tokenResponse.ok) throw new Error("Your session changed. Reload before continuing.");
      const token = await tokenResponse.json();
      const response = await fetch(`/api/v1/auth/${apiRoot}/grants/${grant.id}/read`, { method: "POST", cache: "no-store", credentials: "same-origin", signal: request.signal, headers: { "Content-Type": "application/json", "X-CSRF-Token": token.csrf_token }, body: "{}" });
      if (!response.ok) { const body = await response.json().catch(() => ({})); throw new Error(body.detail ?? "This image cannot be opened. Reload current access."); }
      if (response.headers.get("content-type") !== "image/webp") throw new Error("The review image is unavailable.");
      const blob = await response.blob();
      if (blob.size > 2 * 1024 * 1024 || blob.size === 0) throw new Error("The review image is unavailable.");
      if (revision !== generation.current || document.hidden || active.current?.grant !== grant.id) return;
      const url = URL.createObjectURL(blob); active.current.url = url; setImage(url);
    } catch (failure) {
      if (revision !== generation.current) return;
      close(); setChoices(null);
      setError(`${failure instanceof Error ? failure.message : "The viewing request was interrupted."} Reload before trying again; the request may have been recorded.`);
    } finally { if (revision === generation.current) setBusy(false); }
  }

  async function handleClose() {
    const result = close();
    const revision = generation.current;
    if (await result) {
      if (revision === generation.current) setNotice("Image closed and temporary server access revoked.");
    } else if (revision === generation.current) {
      setChoices(null); setError("Image closed. Revocation could not be confirmed; the temporary grant will expire automatically. Reload before requesting access again.");
    }
  }

  return <div>
    <h1 className="text-2xl font-semibold">{visitPhotos ? "Temporary visit-photo review" : "Temporary image review"}</h1>
    <p className="mt-3">Access depends on your current duty, session and the category rules. Viewing an image does not record a passed check or approve a listing.</p>
    <p className="mt-3">Local synthetic testing only. Real document and staff viewing remain disabled pending approved operating arrangements.</p>
    {!visitPhotos && <><label htmlFor="review-category" className="mt-5 block">Review category</label>
    <select id="review-category" value={category} disabled={busy} onChange={(event) => { close(); setCategory(event.target.value as Category); }} className="mt-2 w-full rounded border p-3">
      {Object.entries(categories).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
    </select></>}
    <button disabled={busy} onClick={() => void load()} className="mt-4 rounded border px-4 py-3 disabled:opacity-40">Reload review access</button>
    {busy && <p role="status" className="mt-4">Checking current access…</p>}
    {error && <p role="alert" className="mt-4 rounded bg-amber-50 p-4">{error}</p>}
    {notice && <p role="status" className="mt-4">{notice}</p>}
    {choices && <div className="mt-5">{choices.items.length === 0 ? <p>No current prepared images are available for this category.</p> : choices.items.map((item, index) => <button key={item.id} disabled={busy} onClick={() => void view(item.id)} className="mb-3 mr-3 rounded bg-emerald-900 px-4 py-3 text-white disabled:opacity-40">View image {index + 1} (page {item.page})</button>)}</div>}
    {image && <section className="mt-5"><p>Temporary access is active. Close this image when you finish.</p><button onClick={() => void handleClose()} className="my-3 rounded border px-4 py-3">Close image and revoke access</button><Image unoptimized src={image} width={1600} height={1600} alt="Private review image" className="h-auto max-w-full" draggable={false} /></section>}
    <Link href="/account/verification-assignments" className="mt-6 block text-emerald-900 underline">Back to assignments</Link>
  </div>;
}
