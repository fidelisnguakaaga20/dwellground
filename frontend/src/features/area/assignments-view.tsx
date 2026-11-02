"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { AccountError, accountMutation } from "@/lib/auth-api";
import { categories, correctionReasons, formatDate, type Assignment, type AssignmentPage, type Category, type StaffCorrection } from "./labels";

type Place = { id: string; label: string };
type Reporter = { id: string };
type Draft = { assignee_id: string; node_id: string; category: Category; due_on: string; replaces_id: string | null };
const field = "mt-1 w-full rounded-lg border border-stone-300 px-3 py-2";
const blank = (): Draft => ({ assignee_id: "", node_id: "", category: "road_access", due_on: "", replaces_id: null });

async function query<T>(url: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(`/api/v1/auth/${url}`, { cache: "no-store", credentials: "same-origin", signal });
  if (!response.ok) throw new AccountError(response.status, response.status === 401 ? "Sign in again to continue." : "Reporter assignments are unavailable. Check your current permission and reload.");
  return response.json() as Promise<T>;
}

export function AssignmentsView() {
  const [duties, setDuties] = useState<Assignment[]>([]);
  const [places, setPlaces] = useState<Place[]>([]);
  const [reporters, setReporters] = useState<Reporter[]>([]);
  const [upheld, setUpheld] = useState<StaffCorrection[]>([]);
  const [draft, setDraft] = useState<Draft>(blank);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  // Kept in memory across retries so a lost response cannot create a duplicate duty.
  const reference = useRef<string | null>(null);
  const clear = useCallback(() => { setDuties([]); setPlaces([]); setReporters([]); setUpheld([]); setDraft(blank()); reference.current = null; }, []);
  const load = useCallback(async (signal?: AbortSignal) => {
    setBusy(true); setError("");
    try {
      const [open, options, people, needed] = await Promise.all([
        query<AssignmentPage>("area-assignments", signal),
        query<{ items: Place[] }>("area-observations/places", signal),
        query<{ items: Reporter[] }>("area-assignments/reporters", signal),
        query<{ items: StaffCorrection[] }>("area-corrections/upheld", signal),
      ]);
      if (signal?.aborted) return;
      setDuties(open.items); setPlaces(options.items); setReporters(people.items); setUpheld(needed.items);
    } catch (failure) {
      if (signal?.aborted) return;
      if (failure instanceof AccountError && failure.status === 401) window.location.replace("/login");
      setError(failure instanceof Error ? failure.message : "Unable to read assignments. Reload to continue.");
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
    event.preventDefault(); if (busy) return;
    setBusy(true); setError(""); setNotice("");
    reference.current ??= crypto.randomUUID();
    try {
      await accountMutation<Assignment>("area-assignments", { ...draft, request_id: reference.current });
      reference.current = null; setDraft(blank());
      await load(); setNotice("Assignment created. The reporter can now submit a note for it.");
    } catch (failure) {
      if (failure instanceof AccountError && failure.status < 500) reference.current = null;
      setError(failure instanceof Error ? failure.message : "Unable to assign. Try again."); setBusy(false);
    }
  }
  async function cancel(item: Assignment) {
    setBusy(true); setError(""); setNotice("");
    try {
      await accountMutation<Assignment>(`area-assignments/${item.id}/cancel`, { expected_version: item.version });
      await load(); setNotice("Assignment cancelled. It stays in the retained history.");
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Unable to cancel. Reload to continue."); setBusy(false);
    }
  }
  function recheck(item: StaffCorrection) {
    reference.current = null;
    setDraft(d => ({ ...blank(), assignee_id: d.assignee_id, node_id: item.node_id, category: item.category, replaces_id: item.observation_id }));
    setNotice("Choose a reporter and due date to recheck this note. It stays public, labelled disputed, until a correction is approved.");
  }
  return (
    <div aria-busy={busy}>
      <h1 className="text-2xl font-semibold tracking-tight">Reporter assignments</h1>
      <p className="mt-2 text-sm leading-relaxed text-stone-600">Reporters can only submit notes for places and topics assigned here.</p>
      {error && <p role="alert" className="mt-4 text-sm text-red-900">{error}</p>}
      {notice && <p role="status" className="mt-4 rounded-lg bg-emerald-50 p-3 text-sm text-emerald-950">{notice}</p>}
      {upheld.length > 0 && <section aria-label="Notes needing a recheck" className="mt-6">
        <h2 className="text-lg font-semibold">Notes needing a recheck</h2>
        {upheld.map(item => (
          <article key={item.id} className="mt-3 rounded-lg border border-stone-200 p-4 text-sm">
            <p className="font-medium">{item.place} · {categories[item.category]}</p>
            <p className="mt-1 break-words">{item.note}</p>
            <p className="mt-2 text-stone-600">{correctionReasons[item.reason]}</p>
            <button onClick={() => recheck(item)} disabled={busy} className="mt-2 underline">Assign a recheck</button>
          </article>
        ))}
      </section>}
      <form onSubmit={event => void save(event)} className="mt-6 space-y-4 text-sm">
        <label className="block">Field reporter
          <select required value={draft.assignee_id} onChange={event => setDraft(d => ({ ...d, assignee_id: event.target.value }))} className={field}>
            <option value="">Choose a reporter</option>
            {reporters.map(person => <option key={person.id} value={person.id}>Reporter {person.id.slice(0, 8)}</option>)}
          </select>
        </label>
        <label className="block">Place
          <select required disabled={Boolean(draft.replaces_id)} value={draft.node_id} onChange={event => setDraft(d => ({ ...d, node_id: event.target.value }))} className={field}>
            <option value="">Choose a place</option>
            {places.map(place => <option key={place.id} value={place.id}>{place.label}</option>)}
          </select>
        </label>
        <label className="block">Category
          <select disabled={Boolean(draft.replaces_id)} value={draft.category} onChange={event => setDraft(d => ({ ...d, category: event.target.value as Category }))} className={field}>
            {Object.entries(categories).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select>
        </label>
        <label className="block">Due date
          <input type="date" required value={draft.due_on} onChange={event => setDraft(d => ({ ...d, due_on: event.target.value }))} className={field} />
        </label>
        <div className="flex flex-wrap gap-3">
          <button disabled={busy} className="rounded-lg bg-emerald-900 px-5 py-3 font-medium text-white disabled:opacity-60">{draft.replaces_id ? "Assign recheck" : "Assign reporter"}</button>
          {draft.replaces_id && <button type="button" onClick={() => { setDraft(blank()); setNotice(""); }} className="rounded-lg border border-stone-300 px-4 py-3">Cancel recheck</button>}
        </div>
      </form>
      <h2 className="mt-8 text-lg font-semibold">Open assignments</h2>
      {!busy && duties.length === 0 && <p className="mt-2 text-sm text-stone-600">No assignments are open.</p>}
      {duties.map(item => (
        <article key={item.id} className="mt-3 rounded-lg border border-stone-200 p-4 text-sm">
          <p className="font-medium">{item.place} · {categories[item.category]}{item.replaces_id ? " · Correction" : ""}</p>
          <p className="mt-1 text-stone-600">Reporter {item.assignee_id.slice(0, 8)} · {item.overdue ? "Overdue: was due" : "Due"} {formatDate(item.due_on)}</p>
          <button onClick={() => void cancel(item)} disabled={busy} className="mt-2 underline">Cancel assignment</button>
        </article>
      ))}
      <Link href="/account/security" className="mt-6 inline-block text-sm text-emerald-900 underline">Back to account security</Link>
    </div>
  );
}
