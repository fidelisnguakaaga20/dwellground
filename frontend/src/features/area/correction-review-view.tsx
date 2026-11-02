"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { AccountError, accountMutation } from "@/lib/auth-api";
import { categories, correctionReasons, correctionStates, dismissals, type Dismissal, type StaffCorrection } from "./labels";

export function CorrectionReviewView() {
  const [queue, setQueue] = useState<StaffCorrection[] | null>(null);
  const [chosen, setChosen] = useState<Record<string, Dismissal>>({});
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const clear = useCallback(() => { setQueue(null); setChosen({}); }, []);
  const load = useCallback(async (signal?: AbortSignal) => {
    setBusy(true); setError("");
    try {
      const response = await fetch("/api/v1/auth/area-corrections/queue", { cache: "no-store", credentials: "same-origin", signal });
      if (response.status === 401) { window.location.replace("/login"); return; }
      if (!response.ok) throw new AccountError(response.status, "Correction review is unavailable. Check your current permission and reload.");
      const view = await response.json() as { items: StaffCorrection[] };
      if (!signal?.aborted) setQueue(view.items);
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

  async function act(item: StaffCorrection, decision: "review" | "uphold" | "dismiss", retract = false) {
    const dismissal_reason = decision === "dismiss" ? chosen[item.id] : null;
    if (decision === "dismiss" && !dismissal_reason) { setError("Choose a reason before dismissing."); return; }
    setBusy(true); setError(""); setNotice("");
    try {
      await accountMutation<StaffCorrection>(`area-corrections/${item.id}/decision`, { expected_version: item.version, decision, dismissal_reason, retract });
      await load();
      setNotice(retract ? "Request upheld and the note removed from public pages. It stays in the retained history." : decision === "uphold" ? "Request upheld. The note now shows Disputed. Assign a recheck from Reporter assignments." : decision === "review" ? "The note now shows Under review." : "Request dismissed. The requester can see the reason.");
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Unable to record the decision. Reload to check."); setBusy(false);
    }
  }
  return (
    <div aria-busy={busy}>
      <h1 className="text-2xl font-semibold tracking-tight">Area correction requests</h1>
      <p className="mt-2 text-sm leading-relaxed text-stone-600">Filing a request changes nothing publicly. Marking one under review or upholding it changes the label on the public note. Remove a note from public pages if it holds personal details.</p>
      {error && <p role="alert" className="mt-4 text-sm text-red-900">{error}</p>}
      {notice && <p role="status" className="mt-4 rounded-lg bg-emerald-50 p-3 text-sm text-emerald-950">{notice}</p>}
      {queue?.length === 0 && <p className="mt-6 text-sm text-stone-600">No requests are waiting.</p>}
      {queue?.map(item => (
        <article key={item.id} className="mt-4 rounded-lg border border-stone-200 p-4 text-sm">
          <p className="font-medium">{item.place} · {categories[item.category]} · {correctionStates[item.state]}</p>
          <p className="mt-2 break-words">Public note: {item.note}</p>
          <p className="mt-2 break-words">{correctionReasons[item.reason]}: {item.body}</p>
          <label className="mt-3 block">Dismissal reason
            <select value={chosen[item.id] ?? ""} onChange={event => setChosen(values => ({ ...values, [item.id]: event.target.value as Dismissal }))} className="mt-1 w-full rounded-lg border border-stone-300 px-3 py-2">
              <option value="">Choose a reason</option>
              {Object.entries(dismissals).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
            </select>
          </label>
          <div className="mt-3 flex flex-wrap gap-3">
            {item.state === "pending" && <button onClick={() => void act(item, "review")} disabled={busy} className="rounded-lg border border-stone-300 px-4 py-2 disabled:opacity-60">Mark under review</button>}
            <button onClick={() => void act(item, "uphold")} disabled={busy} className="rounded-lg bg-emerald-900 px-4 py-2 font-medium text-white disabled:opacity-60">Uphold request</button>
            <button onClick={() => void act(item, "uphold", true)} disabled={busy} className="rounded-lg border border-red-300 px-4 py-2 text-red-900 disabled:opacity-60">Uphold and remove note</button>
            <button onClick={() => void act(item, "dismiss")} disabled={busy} className="rounded-lg border border-stone-300 px-4 py-2 disabled:opacity-60">Dismiss request</button>
          </div>
        </article>
      ))}
      <Link href="/account/security" className="mt-6 inline-block text-sm text-emerald-900 underline">Back to account security</Link>
    </div>
  );
}
