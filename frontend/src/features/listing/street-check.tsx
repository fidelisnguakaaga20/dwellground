"use client";

// SRS-A-004 (decision 223): after a viewing recorded as attended, the renter says once
// whether each of the owner's street answers was right. "Yes" adds to a public count;
// "No" stays private (the owner sees which answer, never who; staff see it in moderation).
import { useEffect, useState, type FormEvent } from "react";

import { accountMutation } from "@/lib/auth-api";

import { QUESTIONS, says, type Fact } from "./street";

type Status = { answers: Partial<Record<Fact, string>>; given: Partial<Record<Fact, boolean>>; can_give: boolean };
type Verdict = "right" | "wrong" | "skip";

export function StreetCheckPanel({ viewingId }: { viewingId: string }) {
  const [status, setStatus] = useState<Status | null>(null);
  const [verdicts, setVerdicts] = useState<Partial<Record<Fact, Verdict>>>({});
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [done, setDone] = useState(false);
  const url = `/api/v1/auth/viewings/${encodeURIComponent(viewingId)}/street-check`;
  useEffect(() => {
    const controller = new AbortController();
    fetch(url, { credentials: "same-origin", cache: "no-store", signal: controller.signal })
      .then(async (response) => { if (response.ok) setStatus((await response.json()) as Status); })
      .catch(() => undefined);
    return () => controller.abort();
  }, [url]);
  if (!status || !status.can_give) return done ? <p role="status" className="mt-6 rounded-xl bg-emerald-50 p-3 text-sm text-emerald-950">Thank you. Your answers help other renters.</p> : null;
  const open = QUESTIONS.filter(({ fact }) => status.answers[fact] && status.given[fact] === undefined);
  const chosen = open.filter(({ fact }) => verdicts[fact] === "right" || verdicts[fact] === "wrong");
  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!status || chosen.length === 0) return;
    setBusy(true); setProblem("");
    try {
      const result = await accountMutation<Status>(`viewings/${viewingId}/street-check`, {
        verdicts: chosen.map(({ fact }) => ({ fact, answer: status.answers[fact], right: verdicts[fact] === "right" })),
      });
      setStatus(result); setVerdicts({}); setDone(true);
    } catch (failure) { setProblem(failure instanceof Error ? failure.message : "Please try again shortly."); }
    finally { setBusy(false); }
  }
  return (
    <section aria-labelledby="street-check-heading" className="mt-6 rounded-xl border border-stone-200 p-4 text-sm">
      <h2 id="street-check-heading" className="font-semibold">Was what the owner said right?</h2>
      <p className="mt-1 text-stone-600">You visited the house, so you can help other renters. Answer only what you saw.</p>
      {done && <p role="status" className="mt-2 rounded-lg bg-emerald-50 p-2 text-emerald-950">Thank you. Your answers help other renters.</p>}
      <form onSubmit={submit} className="mt-3 space-y-3">
        {open.map(({ fact, topic }) => <fieldset key={fact}>
          <legend><span className="font-medium">{topic}:</span> {says(fact, status.answers[fact]!)}</legend>
          <div className="mt-1 flex flex-wrap gap-2">{([["right", "Right"], ["wrong", "Not right"], ["skip", "I did not check"]] as const).map(([value, label]) => <label key={value} className="cursor-pointer">
            <input type="radio" name={`check-${fact}`} value={value} checked={verdicts[fact] === value} onChange={() => setVerdicts({ ...verdicts, [fact]: value })} className="peer sr-only" />
            <span className="block rounded-full border border-stone-300 bg-white px-3 py-1.5 peer-checked:border-emerald-800 peer-checked:bg-emerald-800 peer-checked:text-white peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2">{label}</span>
          </label>)}</div>
        </fieldset>)}
        <button type="submit" disabled={busy || chosen.length === 0} className="rounded-lg bg-emerald-900 px-4 py-2 font-semibold text-white disabled:opacity-60">Send</button>
      </form>
      <p className="mt-2 text-stone-600">&quot;Right&quot; answers show as a number on the house page. &quot;Not right&quot; answers are private: the owner is asked to check, and is never told who said it.</p>
      {problem && <p role="alert" className="mt-2 text-red-900">{problem}</p>}
    </section>
  );
}
