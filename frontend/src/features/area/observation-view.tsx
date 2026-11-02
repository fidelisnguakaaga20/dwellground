"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { AccountError, accountMutation } from "@/lib/auth-api";
import { categories, formatDate, methods, reasons, scopes, sources, states, type Assignment, type AssignmentPage, type Method, type Observation, type ObservationPage, type Scope, type Source } from "./labels";

type Draft = { assignment: string; source_type: Source; method: Method; scope: Scope; observed_on: string; body: string };
const field = "mt-1 w-full rounded-lg border border-stone-300 px-3 py-2";
const blank = (): Draft => ({ assignment: "", source_type: "reporter", method: "site_visit", scope: "whole_area", observed_on: "", body: "" });

async function query<T>(url: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(`/api/v1/auth/${url}`, { cache: "no-store", credentials: "same-origin", signal });
  if (!response.ok) throw new AccountError(response.status, response.status === 401 ? "Sign in again to continue." : "Area observation access is unavailable. Check your current permission and reload.");
  return response.json() as Promise<T>;
}

export function ObservationView() {
  const [duties, setDuties] = useState<Assignment[]>([]);
  const [mine, setMine] = useState<ObservationPage | null>(null);
  const [draft, setDraft] = useState<Draft>(blank);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  // Kept in memory across retries so a lost response cannot create a duplicate note.
  const reference = useRef<string | null>(null);
  const clear = useCallback(() => { setDuties([]); setMine(null); setDraft(blank()); reference.current = null; }, []);
  const load = useCallback(async (signal?: AbortSignal) => {
    setBusy(true); setError("");
    try {
      const [open, own] = await Promise.all([query<AssignmentPage>("area-assignments/mine", signal), query<ObservationPage>("area-observations/mine", signal)]);
      if (signal?.aborted) return;
      setDuties(open.items); setMine(own);
    } catch (failure) {
      if (signal?.aborted) return;
      if (failure instanceof AccountError && failure.status === 401) window.location.replace("/login");
      setError(failure instanceof Error ? failure.message : "Unable to read observations. Reload to continue.");
    } finally { if (!signal?.aborted) setBusy(false); }
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    const refresh = () => { void load(controller.signal); };
    refresh();
    window.addEventListener("pagehide", clear);
    return () => { controller.abort(); clear(); window.removeEventListener("pagehide", clear); };
  }, [clear, load]);

  const duty = duties.find(item => item.id === draft.assignment);
  async function save(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault(); if (busy || !duty) return;
    setBusy(true); setError(""); setNotice("");
    reference.current ??= crypto.randomUUID();
    const { source_type, method, scope, observed_on, body } = draft;
    try {
      await accountMutation<Observation>("area-observations", { request_id: reference.current, node_id: duty.node_id, category: duty.category, replaces_id: duty.replaces_id, source_type, method, scope, observed_on, body });
      reference.current = null; setDraft(blank());
      await load(); setNotice("Note submitted for independent review. It is not public until an administrator approves it.");
    } catch (failure) {
      // A refused note was never stored, so an edited retry may use a new reference.
      if (failure instanceof AccountError && failure.status < 500) reference.current = null;
      setError(failure instanceof Error ? failure.message : "Unable to submit. Try again; your note was kept here.");
      setBusy(false);
    }
  }
  async function withdraw(item: Observation) {
    setBusy(true); setError(""); setNotice("");
    try {
      await accountMutation<Observation>(`area-observations/${item.id}/withdraw`, { expected_version: item.version });
      await load(); setNotice("Note withdrawn. It stays in the retained history.");
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Unable to withdraw. Reload to continue."); setBusy(false);
    }
  }
  const numeric = duty?.category === "transport" || duty?.category === "commuting";
  return (
    <div aria-busy={busy}>
      <h1 className="text-2xl font-semibold tracking-tight">Area observations</h1>
      <p className="mt-2 text-sm leading-relaxed text-stone-600">Write what you observed, not conclusions. An administrator reviews each note before it can appear in a public guide.</p>
      {error && <p role="alert" className="mt-4 text-sm text-red-900">{error}</p>}
      {notice && <p role="status" className="mt-4 rounded-lg bg-emerald-50 p-3 text-sm text-emerald-950">{notice}</p>}
      {!busy && duties.length === 0 && <p className="mt-6 rounded-lg bg-stone-50 p-4 text-sm text-stone-600">You have no open assignments. An administrator assigns the places and topics to report on.</p>}
      {duties.length > 0 && <form onSubmit={event => void save(event)} className="mt-6 space-y-4 text-sm">
        <label className="block">Assignment
          <select required value={draft.assignment} onChange={event => { reference.current = null; setDraft(d => ({ ...d, assignment: event.target.value })); }} className={field}>
            <option value="">Choose an assignment</option>
            {duties.map(item => <option key={item.id} value={item.id} disabled={item.overdue}>{item.place} · {categories[item.category]}{item.replaces_id ? " · Correction" : ""} · {item.overdue ? "Overdue" : `Due ${formatDate(item.due_on)}`}</option>)}
          </select>
        </label>
        {duty?.replaces_body && <p className="rounded-lg bg-stone-50 p-3 break-words text-stone-700">Note to recheck: {duty.replaces_body}</p>}
        <label className="block">Source type
          <select value={draft.source_type} onChange={event => setDraft(d => ({ ...d, source_type: event.target.value as Source }))} className={field}>
            {Object.entries(sources).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select>
        </label>
        <label className="block">Method
          <select value={draft.method} onChange={event => setDraft(d => ({ ...d, method: event.target.value as Method }))} className={field}>
            {Object.entries(methods).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select>
        </label>
        <label className="block">Geographic scope
          <select value={draft.scope} onChange={event => setDraft(d => ({ ...d, scope: event.target.value as Scope }))} className={field}>
            {Object.entries(scopes).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select>
        </label>
        <label className="block">Observation date
          <input type="date" required value={draft.observed_on} onChange={event => setDraft(d => ({ ...d, observed_on: event.target.value }))} className={field} />
        </label>
        <label className="block">Written note
          <textarea required minLength={20} maxLength={1000} rows={5} value={draft.body} onChange={event => setDraft(d => ({ ...d, body: event.target.value }))} className={field} />
        </label>
        <p className="text-stone-600">{numeric ? "Do not include fares, amounts of money or journey times. " : ""}Do not include names, phone numbers, email addresses or links.</p>
        <button disabled={busy} className="rounded-lg bg-emerald-900 px-5 py-3 font-medium text-white disabled:opacity-60">{duty?.replaces_id ? "Submit correction" : "Submit note"}</button>
      </form>}
      <h2 className="mt-8 text-lg font-semibold">Your notes</h2>
      {mine?.items.length === 0 && <p className="mt-2 text-sm text-stone-600">You have not submitted any notes.</p>}
      {mine?.items.map(item => (
        <article key={item.id} className="mt-3 rounded-lg border border-stone-200 p-4 text-sm">
          <p className="font-medium">{item.place} · {categories[item.category]}</p>
          <p className="mt-1 break-words">{item.body}</p>
          <p className="mt-2 text-stone-600">{states[item.state]}{item.decision_reason ? `: ${reasons[item.decision_reason]}` : ""} · Observed {formatDate(item.observed_on)}</p>
          {item.state === "pending" && <button onClick={() => void withdraw(item)} disabled={busy} className="mt-2 underline">Withdraw note</button>}
        </article>
      ))}
      <Link href="/account/security" className="mt-6 inline-block text-sm text-emerald-900 underline">Back to account security</Link>
    </div>
  );
}
