"use client";

import { useEffect, useState } from "react";
import { AccountError, accountMutation } from "@/lib/auth-api";

// Stays Stage 0 (SRS-A-001): one optional question; staff see totals only.
type Answer = "need_now" | "needed" | "no" | "private";
type Status = { answer: Answer | null; answered_at: string | null; changed_at: string | null };
type Week = { week_starting: string } & Record<Answer, number>;
type Counts = { total: number; weeks: Week[] } & Record<Answer, number>;

export const ANSWERS: Record<Answer, string> = {
  need_now: "Yes, I need one now",
  needed: "Yes, I needed one earlier",
  no: "No",
  private: "Prefer not to say",
};
const ORDER = Object.keys(ANSWERS) as Answer[];
const HIDDEN = "dwellground-stay-question-hidden";
const button = "rounded-lg border border-stone-300 px-4 py-2 text-sm focus-visible:outline-2 focus-visible:outline-offset-4 disabled:opacity-60";
const chosen = "rounded-lg bg-emerald-900 px-4 py-2 text-sm font-semibold text-white focus-visible:outline-2 focus-visible:outline-offset-4 disabled:opacity-60";

function hiddenHere() {
  try { return window.localStorage.getItem(HIDDEN) === "1"; } catch { return false; }
}

function hideHere(value: boolean) {
  try {
    if (value) window.localStorage.setItem(HIDDEN, "1");
    else window.localStorage.removeItem(HIDDEN);
  } catch { /* storage unavailable: the card simply shows again */ }
}

export function StayQuestion() {
  const [status, setStatus] = useState<Status | null>(null);
  const [hidden, setHidden] = useState(false);
  const [changing, setChanging] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    fetch("/api/v1/auth/stay-demand", { credentials: "same-origin", cache: "no-store", signal: controller.signal })
      .then(response => (response.ok ? response.json() as Promise<Status> : null))
      .then(value => {
        if (controller.signal.aborted || value === null) return;
        setHidden(value.answer === null && hiddenHere());
        setStatus(value);
      })
      .catch(() => undefined);
    return () => controller.abort();
  }, []);

  async function send(path: string, payload: Record<string, unknown>, done: string) {
    setBusy(true); setProblem(""); setNotice("");
    try {
      setStatus(await accountMutation<Status>(path, payload));
      setChanging(false);
      setNotice(done);
    } catch (failure) {
      setProblem(failure instanceof AccountError ? failure.message : "Please try again shortly.");
    } finally { setBusy(false); }
  }

  if (status === null) return null;
  if (hidden) {
    return (
      <button type="button" onClick={() => { hideHere(false); setHidden(false); }} className="mt-4 block text-sm text-emerald-900 underline">
        Answer the short-stay question
      </button>
    );
  }
  const asking = status.answer === null || changing;
  return (
    <section aria-labelledby="stay-question-heading" className="mt-6 rounded-xl border border-stone-200 p-4 text-sm" aria-busy={busy}>
      <h2 id="stay-question-heading" className="font-semibold">A quick question (optional)</h2>
      {asking ? (
        <fieldset className="mt-2">
          <legend className="leading-relaxed">While looking for a home, do you need somewhere to stay for a few nights or weeks?</legend>
          <div className="mt-3 flex flex-wrap gap-2">
            {ORDER.map(key => (
              <button key={key} type="button" disabled={busy} aria-pressed={status.answer === key}
                onClick={() => void send("stay-demand", { answer: key }, "Thank you. You can change or remove your answer at any time.")}
                className={status.answer === key ? chosen : button}>
                {ANSWERS[key]}
              </button>
            ))}
          </div>
        </fieldset>
      ) : (
        <p className="mt-2">Your answer: <span className="font-medium">{ANSWERS[status.answer as Answer]}</span></p>
      )}
      <p className="mt-3 text-stone-600">Why we ask: we may add checked short stays later. Only you see your answer; our team sees totals only. It never changes what you see or how listings are checked, and it is deleted after 12 months.</p>
      <div className="mt-3 flex flex-wrap gap-4">
        {status.answer === null && (
          <button type="button" disabled={busy} onClick={() => { hideHere(true); setHidden(true); }} className="text-emerald-900 underline">Not now</button>
        )}
        {status.answer !== null && !changing && (
          <button type="button" disabled={busy} onClick={() => { setChanging(true); setNotice(""); }} className="text-emerald-900 underline">Change answer</button>
        )}
        {status.answer !== null && (
          <button type="button" disabled={busy} onClick={() => void send("stay-demand/remove", {}, "Your answer was removed.")} className="text-red-900 underline">Remove my answer</button>
        )}
      </div>
      {problem && <p role="alert" className="mt-3 text-red-900">{problem}</p>}
      <p role="status" className="mt-3 text-emerald-950">{notice}</p>
    </section>
  );
}

export function StayDemandCounts() {
  const [counts, setCounts] = useState<Counts | null>(null);
  const [problem, setProblem] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    fetch("/api/v1/auth/moderation/stay-demand", { credentials: "same-origin", cache: "no-store", signal: controller.signal })
      .then(response => {
        if (!response.ok) throw new Error(response.status === 403 ? "You do not have access to this page." : "This is unavailable right now. Please try again shortly.");
        return response.json() as Promise<Counts>;
      })
      .then(value => { if (!controller.signal.aborted) setCounts(value); })
      .catch((failure: Error) => { if (!controller.signal.aborted) setProblem(failure.message); });
    return () => controller.abort();
  }, []);
  if (problem) return <p role="alert" className="mt-4 text-sm text-red-900">{problem}</p>;
  if (!counts) return <p role="status" className="mt-4 text-sm">Loading totals…</p>;
  return (
    <section aria-labelledby="stay-demand-heading" className="mt-6 text-sm">
      <h2 id="stay-demand-heading" className="font-semibold">Short-stay question: totals only</h2>
      <p className="mt-1 text-stone-600">How many people said they need somewhere to stay while searching. Individual answers and who gave them are never shown.</p>
      <dl className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-5">
        <div className="rounded-lg bg-stone-50 p-3"><dt className="text-stone-600">All answers</dt><dd className="text-lg font-semibold">{counts.total}</dd></div>
        {ORDER.map(key => <div key={key} className="rounded-lg bg-stone-50 p-3"><dt className="text-stone-600">{ANSWERS[key]}</dt><dd className="text-lg font-semibold">{counts[key]}</dd></div>)}
      </dl>
      {/* Wider than a phone: focusable so keyboard users can scroll it. */}
      <div className="mt-4 overflow-x-auto focus-visible:outline-2 focus-visible:outline-offset-4" tabIndex={0} role="region" aria-label="Answers by week, newest first">
        <table className="w-full min-w-[32rem] text-left">
          <caption className="sr-only">Answers by week, newest first</caption>
          <thead><tr className="border-b border-stone-200"><th scope="col" className="py-2 pr-3">Week starting</th>{ORDER.map(key => <th key={key} scope="col" className="py-2 pr-3 font-medium">{ANSWERS[key]}</th>)}</tr></thead>
          <tbody>
            {counts.weeks.map(week => (
              <tr key={week.week_starting} className="border-b border-stone-100">
                <th scope="row" className="py-2 pr-3 font-normal">{new Date(`${week.week_starting}T00:00:00Z`).toLocaleDateString("en-NG", { timeZone: "UTC", day: "numeric", month: "short" })}</th>
                {ORDER.map(key => <td key={key} className="py-2 pr-3">{week[key]}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
