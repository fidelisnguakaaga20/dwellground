"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { AccountError, propertyEvidenceUpload, propertyMutation, propertyQuery } from "@/lib/auth-api";

type Document = { id: string; purpose: "identity" | "letting_authority"; state: "quarantined" | "removed" | "withdrawn"; version: number; byte_size: number; document_format: string; binding_current: boolean; scan_state: "not_scanned" | "pending" | "running" | "retry" | "blocked" | "failed" | "rejected" | "scanned" | "cancelled" | "stale"; preview_available: false; derivative_state: "unavailable" | "pending" | "running" | "retry" | "failed" | "ready" | "cancelled" | "stale"; derivative_pages: number | null };
type Listing = { items: Document[]; synthetic_intake_available: boolean; intake_enabled: false; staff_file_access_enabled: false };

function preparationMessage(row: Document) {
  const messages = {
    unavailable: "Private document pages have not been prepared.",
    pending: "Waiting to prepare private document pages.",
    running: "Preparing private document pages.",
    retry: "Preparation was interrupted; retry scheduled.",
    failed: "Private document pages could not be prepared.",
    ready: `${row.derivative_pages ?? "Unknown"} private page(s) prepared. Viewing remains disabled.`,
    cancelled: "Page preparation cancelled; retained files and history remain.",
    stale: "The prepared-page context is no longer current. Viewing remains disabled."
  };
  return messages[row.derivative_state] ?? "Page preparation status unavailable.";
}

function scanMessage(state: Document["scan_state"]) {
  const messages = {
    not_scanned: "Not scanned.", pending: "Waiting for antivirus scanning.",
    running: "Antivirus scanning in progress.", retry: "Scanner unavailable; retry scheduled.",
    blocked: "Scanning blocked. No usable scan result.", failed: "Scanning could not finish.",
    rejected: "Scanner rejected this document. It cannot be opened.",
    scanned: "Antivirus scan recorded. Safe viewing is still unavailable.",
    cancelled: "Scanning cancelled; retained history remains.",
    stale: "Saved context or scan is no longer current. No usable scan result."
  };
  return messages[state] ?? "Scan status unavailable.";
}

export function EvidenceDocumentsView({ propertyId }: { propertyId: string }) {
  const [data, setData] = useState<Listing | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [purpose, setPurpose] = useState("identity");
  const [confirmed, setConfirmed] = useState(false);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [inputKey, setInputKey] = useState(0);
  const generation = useRef(0);
  const base = `/${encodeURIComponent(propertyId)}/evidence`;
  const wipe = useCallback(() => { generation.current++; setData(null); setFile(null); setConfirmed(false); setPurpose("identity"); setNotice(""); setInputKey(key => key + 1); }, []);
  const load = useCallback(async (signal?: AbortSignal) => {
    wipe(); const turn = generation.current; setBusy(true); setError("");
    try {
      const result = await propertyQuery<Listing>(base, signal);
      if (signal?.aborted || turn !== generation.current) return false;
      setData(result); return true;
    } catch (failure) {
      if (signal?.aborted || turn !== generation.current) return false;
      if (failure instanceof AccountError && failure.status === 401) window.location.replace("/login");
      setError(failure instanceof Error ? failure.message : "Document status is unavailable. Reload records."); return false;
    } finally { if (!signal?.aborted && turn === generation.current) setBusy(false); }
  }, [base, wipe]);
  useEffect(() => {
    const controller = new AbortController();
    const refresh = () => { if (!document.hidden) void load(controller.signal); };
    const visibility = () => { if (document.hidden) { wipe(); setBusy(false); } else refresh(); };
    refresh(); window.addEventListener("focus", refresh); window.addEventListener("pageshow", refresh); window.addEventListener("pagehide", wipe); document.addEventListener("visibilitychange", visibility);
    return () => { controller.abort(); wipe(); window.removeEventListener("focus", refresh); window.removeEventListener("pageshow", refresh); window.removeEventListener("pagehide", wipe); document.removeEventListener("visibilitychange", visibility); };
  }, [load, wipe]);
  async function upload(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault(); if (!data?.synthetic_intake_available || !file || !confirmed || busy) return;
    if (file.size === 0 || file.size > 10 * 1024 * 1024) { setError("Choose a generated fixture of at most 10 MiB."); return; }
    const turn = ++generation.current; setBusy(true); setError(""); setNotice("");
    try {
      await propertyEvidenceUpload<Document>(propertyId, purpose, crypto.randomUUID(), file);
      if (turn !== generation.current) return;
      if (await load()) setNotice("Fixture retained in private quarantine. Scanning is separate from file access, verification and publication.");
    } catch (failure) {
      if (turn !== generation.current) return;
      wipe(); setBusy(false); setError(`${failure instanceof Error ? failure.message : "The upload result is uncertain."} Reload document records to check what was saved before selecting a file again.`);
    }
  }
  async function remove(row: Document) {
    if (busy) return;
    const turn = ++generation.current; setBusy(true); setError(""); setNotice("");
    try {
      await propertyMutation<Document>(`${base}/${encodeURIComponent(row.id)}/remove`, { expected_version: row.version });
      if (turn !== generation.current) return;
      if (await load()) setNotice("Removed from the selection. The original and withdrawal history remain retained; deletion is not complete.");
    } catch (failure) {
      if (turn !== generation.current) return;
      wipe(); setBusy(false); setError(`${failure instanceof Error ? failure.message : "The removal result is uncertain."} Reload document records before another action.`);
    }
  }
  return <section aria-label="Private document records" className="mt-7 min-w-0 space-y-4 border-t border-stone-200 pt-5">
    <h2 className="text-lg font-semibold">Private document records</h2>
    <p className="text-sm">Documents cannot be opened by owners or staff. An antivirus scan does not make a document safe to view or establish verification. No retained record establishes identity, letting authority or approval.</p>
    {error && <p role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-800">{error}</p>}
    {notice && <p role="status" className="rounded-lg bg-emerald-50 p-3 text-sm">{notice}</p>}
    <button type="button" disabled={busy} className="text-sm underline disabled:opacity-50" onClick={() => void load()}>Reload document records</button>
    {busy && <p role="status" className="text-sm">Checking private document status…</p>}
    {data && <>
      {!data.synthetic_intake_available && <p className="rounded-lg bg-amber-50 p-3 text-sm">Document intake is disabled. Do not send real documents. The remaining operating and scanning arrangements must be approved separately.</p>}
      {data.synthetic_intake_available && <form onSubmit={upload} className="rounded-lg border border-amber-300 p-4"><fieldset disabled={busy} className="min-w-0 space-y-4"><legend className="font-semibold">Test harness only — generated fixtures</legend>
        <p className="text-sm">This control exists only in the guarded synthetic test environment. Use a generated PDF (1–20 pages), JPEG, PNG or WebP, up to 10 MiB. Never choose an actual identity or authority document.</p>
        <div><label htmlFor="evidence-purpose" className="block text-sm">Fixture purpose</label><select id="evidence-purpose" className="mt-2 w-full rounded-lg border border-stone-300 p-3 text-sm" value={purpose} onChange={event => setPurpose(event.target.value)}><option value="identity">Identity evidence</option><option value="letting_authority">Property-specific letting authority</option></select></div>
        <label className="block text-sm">Generated fixture file<input key={inputKey} type="file" accept="application/pdf,image/jpeg,image/png,image/webp" required className="mt-2 block w-full min-w-0 text-sm" onChange={event => { setFile(event.target.files?.[0] ?? null); setConfirmed(false); }} /></label>
        <label className="flex items-start gap-2 text-sm"><input type="checkbox" required checked={confirmed} onChange={event => setConfirmed(event.target.checked)} />This file is a generated synthetic fixture.</label>
        <button type="submit" disabled={!file || !confirmed || busy} className="w-full rounded-lg bg-emerald-950 p-3 text-sm text-white disabled:opacity-50">Retain generated fixture in quarantine</button>
      </fieldset></form>}
      <ol className="space-y-3">{data.items.map((row, index) => <li key={row.id} className="min-w-0 rounded-lg border border-stone-200 p-4 text-sm" data-testid="evidence-document">
        <p className="font-semibold">Document {index + 1}: {row.purpose === "identity" ? "Identity evidence" : "Property-specific letting authority"}</p>
        <p className="mt-2">{row.document_format} · {row.byte_size.toLocaleString()} bytes · {row.state}</p>
        <p className="mt-2">{scanMessage(row.scan_state)} {row.binding_current ? "Saved context is current." : "Removed, withdrawn or saved context changed."} No file access or verification.</p>
        <p className="mt-2">{preparationMessage(row)}</p>
        {row.state === "quarantined" && <button type="button" disabled={busy} className="mt-3 text-red-800 underline disabled:opacity-50" onClick={() => void remove(row)}>Remove document {index + 1} from selection</button>}
      </li>)}</ol>
      {data.items.length === 0 && <p className="text-sm">No document records for this private draft.</p>}
    </>}
  </section>;
}
