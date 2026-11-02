"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { AccountError, accountMutation } from "@/lib/auth-api";
import { categories, correctionReasons, correctionStates, dismissals, type CorrectionReason, type OwnCorrection } from "./labels";

const field = "mt-1 w-full rounded-lg border border-stone-300 px-3 py-2";
const identifier = /^[0-9a-f-]{36}$/;

export function CorrectionView({ note }: { note: string | null }) {
  const target = note && identifier.test(note) ? note : null;
  const [mine, setMine] = useState<OwnCorrection[] | null>(null);
  const [reason, setReason] = useState<CorrectionReason>("incorrect");
  const [body, setBody] = useState("");
  const [sent, setSent] = useState(false);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  // Kept in memory across retries so a lost response cannot file a duplicate request.
  const reference = useRef<string | null>(null);
  const clear = useCallback(() => { setMine(null); setBody(""); reference.current = null; }, []);
  const load = useCallback(async (signal?: AbortSignal) => {
    setBusy(true); setError("");
    try {
      const response = await fetch("/api/v1/auth/area-corrections/mine", { cache: "no-store", credentials: "same-origin", signal });
      if (response.status === 401) { window.location.replace("/login"); return; }
      if (!response.ok) throw new AccountError(response.status, "Correction requests are available to tenant accounts.");
      const view = await response.json() as { items: OwnCorrection[] };
      if (!signal?.aborted) setMine(view.items);
    } catch (failure) {
      if (signal?.aborted) return;
      setError(failure instanceof Error ? failure.message : "Unable to read your requests. Reload to continue.");
    } finally { if (!signal?.aborted) setBusy(false); }
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    const refresh = () => { void load(controller.signal); };
    refresh();
    window.addEventListener("pagehide", clear);
    return () => { controller.abort(); clear(); window.removeEventListener("pagehide", clear); };
  }, [clear, load]);

  async function save(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault(); if (busy || !target) return;
    setBusy(true); setError(""); setNotice("");
    reference.current ??= crypto.randomUUID();
    try {
      await accountMutation<OwnCorrection>("area-corrections", { request_id: reference.current, observation_id: target, reason, body });
      reference.current = null; setBody(""); setSent(true);
      await load(); setNotice("Request received. An administrator will review it; what you wrote stays private.");
    } catch (failure) {
      // A refused request was never stored, so an edited retry may use a new reference.
      if (failure instanceof AccountError && failure.status < 500) reference.current = null;
      setError(failure instanceof Error ? failure.message : "Unable to send. Try again; your text was kept here.");
      setBusy(false);
    }
  }
  return (
    <div aria-busy={busy}>
      <h1 className="text-2xl font-semibold tracking-tight">Correction requests</h1>
      <p className="mt-2 text-sm leading-relaxed text-stone-600">Tell us what looks wrong in an area note. Your request and your identity are not shown publicly. An administrator decides what happens next.</p>
      {error && <p role="alert" className="mt-4 text-sm text-red-900">{error}</p>}
      {notice && <p role="status" className="mt-4 rounded-lg bg-emerald-50 p-3 text-sm text-emerald-950">{notice}</p>}
      {target && !sent && mine && <form onSubmit={event => void save(event)} className="mt-6 space-y-4 text-sm">
        <label className="block">What is the problem?
          <select value={reason} onChange={event => setReason(event.target.value as CorrectionReason)} className={field}>
            {Object.entries(correctionReasons).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select>
        </label>
        <label className="block">Explain what you saw
          <textarea required minLength={20} maxLength={1000} rows={5} value={body} onChange={event => setBody(event.target.value)} className={field} />
        </label>
        <p className="text-stone-600">Do not include phone numbers, email addresses or links.</p>
        <button disabled={busy} className="rounded-lg bg-emerald-900 px-5 py-3 font-medium text-white disabled:opacity-60">Send request</button>
      </form>}
      {!target && <p className="mt-6 text-sm text-stone-600">To request a change, open a note in an <Link href="/areas" className="text-emerald-900 underline">area guide</Link> and choose Request a correction.</p>}
      <h2 className="mt-8 text-lg font-semibold">Your requests</h2>
      {mine?.length === 0 && <p className="mt-2 text-sm text-stone-600">You have not sent any requests.</p>}
      {mine?.map(item => (
        <article key={item.id} className="mt-3 rounded-lg border border-stone-200 p-4 text-sm">
          <p className="font-medium">{item.place} · {categories[item.category]}</p>
          <p className="mt-1 break-words">{item.body}</p>
          <p className="mt-2 text-stone-600">{correctionStates[item.state]}{item.dismissal_reason ? `: ${dismissals[item.dismissal_reason]}` : ""}</p>
        </article>
      ))}
      <Link href="/account/security" className="mt-6 inline-block text-sm text-emerald-900 underline">Back to account security</Link>
    </div>
  );
}
