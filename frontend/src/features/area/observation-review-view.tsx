"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { AccountError, accountMutation } from "@/lib/auth-api";
import { categories, formatDate, methods, reasons, scopes, sources, type Observation, type QueueItem, type QueuePage, type Reason } from "./labels";

export function ObservationReviewView() {
  const [queue, setQueue] = useState<QueuePage | null>(null);
  const [chosen, setChosen] = useState<Record<string, Reason>>({});
  const [supports, setSupports] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const clear = useCallback(() => { setQueue(null); setChosen({}); setSupports({}); }, []);
  const load = useCallback(async (signal?: AbortSignal) => {
    setBusy(true); setError("");
    try {
      const response = await fetch("/api/v1/auth/area-observations/queue", { cache: "no-store", credentials: "same-origin", signal });
      if (response.status === 401) { window.location.replace("/login"); return; }
      if (!response.ok) throw new AccountError(response.status, "Observation review is unavailable. Check your current permission and reload.");
      const view = await response.json() as QueuePage;
      if (!signal?.aborted) setQueue(view);
    } catch (failure) {
      if (signal?.aborted) return;
      setQueue(null); setError(failure instanceof Error ? failure.message : "Unable to read the queue. Reload to continue.");
    } finally { if (!signal?.aborted) setBusy(false); }
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    const refresh = () => { void load(controller.signal); };
    refresh();
    window.addEventListener("pagehide", clear);
    return () => { controller.abort(); clear(); window.removeEventListener("pagehide", clear); };
  }, [clear, load]);

  async function decide(item: QueueItem, decision: "approve" | "reject") {
    const reason = decision === "reject" ? chosen[item.id] : null;
    if (decision === "reject" && !reason) { setError("Choose a reason before rejecting."); return; }
    setBusy(true); setError(""); setNotice("");
    try {
      await accountMutation<Observation>(`area-observations/${item.id}/decision`, { expected_version: item.version, decision, reason, corroborates_id: decision === "approve" ? supports[item.id] || null : null });
      await load(); setNotice(decision === "approve" ? "Note approved. It appears only where the current pilot decision covers its area and category." : "Note rejected. The submitter can see the reason.");
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Unable to record the decision. Reload to check."); setBusy(false);
    }
  }
  return (
    <div aria-busy={busy}>
      <h1 className="text-2xl font-semibold tracking-tight">Area observation review</h1>
      <p className="mt-2 text-sm leading-relaxed text-stone-600">Check that each note states only what its source and method support. Reject anything with personal details, or claims a short observation cannot show.</p>
      {error && <p role="alert" className="mt-4 text-sm text-red-900">{error}</p>}
      {notice && <p role="status" className="mt-4 rounded-lg bg-emerald-50 p-3 text-sm text-emerald-950">{notice}</p>}
      {queue?.items.length === 0 && <p className="mt-6 text-sm text-stone-600">No notes are awaiting review.</p>}
      {queue?.items.map(item => (
        <article key={item.id} className="mt-4 rounded-lg border border-stone-200 p-4 text-sm">
          <p className="font-medium">{item.place} · {categories[item.category]}{item.replaces_id ? " · Correction" : ""}</p>
          <p className="mt-2 break-words">{item.body}</p>
          <p className="mt-2 text-stone-600">{sources[item.source_type]} · {methods[item.method]} · {scopes[item.scope]} · Observed {formatDate(item.observed_on)}</p>
          <label className="mt-3 block">Rejection reason
            <select value={chosen[item.id] ?? ""} onChange={event => setChosen(values => ({ ...values, [item.id]: event.target.value as Reason }))} className="mt-1 w-full rounded-lg border border-stone-300 px-3 py-2">
              <option value="">Choose a reason</option>
              {Object.entries(reasons).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
            </select>
          </label>
          {item.candidates.length > 0 && <label className="mt-3 block">Independently supports
            <select value={supports[item.id] ?? ""} onChange={event => setSupports(values => ({ ...values, [item.id]: event.target.value }))} className="mt-1 w-full rounded-lg border border-stone-300 px-3 py-2">
              <option value="">No independent support recorded</option>
              {item.candidates.map(candidate => <option key={candidate.id} value={candidate.id}>{formatDate(candidate.observed_on)}: {candidate.body.slice(0, 80)}</option>)}
            </select>
          </label>}
          <div className="mt-3 flex flex-wrap gap-3">
            <button onClick={() => void decide(item, "approve")} disabled={busy} className="rounded-lg bg-emerald-900 px-4 py-2 font-medium text-white disabled:opacity-60">Approve note</button>
            <button onClick={() => void decide(item, "reject")} disabled={busy} className="rounded-lg border border-stone-300 px-4 py-2 disabled:opacity-60">Reject note</button>
          </div>
        </article>
      ))}
      <Link href="/account/security" className="mt-6 inline-block text-sm text-emerald-900 underline">Back to account security</Link>
    </div>
  );
}
