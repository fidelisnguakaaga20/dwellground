"use client";

import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";
import { PasswordInput } from "@/components/password-input";
import { passwordField, PasswordOrGoogle } from "@/features/auth/google";
import { AccountError, accountMutation, currentAccount } from "@/lib/auth-api";

type Item = { category: string; label: string; period: string; outcome: string };
const field = "mt-2 w-full rounded-lg border border-stone-300 px-3 py-3";
const primary = "w-full rounded-lg bg-emerald-900 px-5 py-3 text-sm font-medium text-white focus-visible:outline-2 focus-visible:outline-offset-4 disabled:opacity-60";

function problemText(failure: unknown) {
  return failure instanceof Error ? failure.message : "Please try again shortly.";
}

export function RetentionPage() {
  const [items, setItems] = useState<Item[] | null>(null);
  const [problem, setProblem] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    fetch("/api/v1/privacy/retention", { cache: "no-store", signal: controller.signal })
      .then(async response => { if (!response.ok) throw new Error(); setItems((await response.json()).items); })
      .catch(() => { if (!controller.signal.aborted) setProblem("The retention schedule is unavailable right now. Please try again shortly."); });
    return () => controller.abort();
  }, []);
  return <>
    <h1 className="text-2xl font-semibold">How long we keep your data</h1>
    <p role="note" className="mt-4 rounded-lg bg-amber-50 p-3 text-sm text-amber-950">Proposed periods. They have not yet been reviewed under the Nigeria Data Protection Act and may change before real launch.</p>
    <p className="mt-4 text-sm leading-relaxed">We keep each kind of record only as long as it is needed. When a period ends, the record is deleted or stripped of anything that identifies you.</p>
    {problem && <p role="alert" className="mt-4 text-sm text-red-900">{problem}</p>}
    {!items && !problem && <p className="mt-4 text-sm" role="status">Loading…</p>}
    {items && <ul className="mt-6 divide-y divide-stone-200 rounded-xl border border-stone-200 text-sm" aria-label="Retention schedule">
      {items.map(item => <li key={item.category} className="p-4">
        <p className="font-medium">{item.label}</p>
        <p className="mt-1">Kept for {item.period}.</p>
        <p className="mt-1 text-stone-600">Then: {item.outcome}.</p>
      </li>)}
    </ul>}
    <p className="mt-6 text-sm leading-relaxed">Google sign-in is optional. If you connect Google, we keep your Google account ID and the email Google gave us until you disconnect it or your account is anonymised, and Google knows when you sign in to DWELLGROUND. We never keep Google passwords or tokens.</p>
    <p className="mt-6 text-sm">Signed in? <Link href="/account/privacy" className="text-emerald-900 underline">Download your data</Link>.</p>
  </>;
}

export function MyDataPage() {
  const [ready, setReady] = useState(false);
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [notice, setNotice] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    currentAccount(controller.signal).then(() => setReady(true)).catch(failure => {
      if (controller.signal.aborted) return;
      if (failure instanceof AccountError && failure.status === 401) window.location.replace("/login");
      else setProblem("Unable to check your account. Reload to try again.");
    });
    const hide = () => { setPassword(""); setNotice(""); };
    window.addEventListener("pagehide", hide);
    return () => { controller.abort(); window.removeEventListener("pagehide", hide); };
  }, []);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true); setProblem(""); setNotice("");
    try {
      const data = await accountMutation<unknown>("privacy/export", passwordField(password));
      // Built in memory and handed straight to the browser; nothing is stored by the page.
      const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
      const link = document.createElement("a");
      link.href = url; link.download = "dwellground-my-data.json";
      document.body.appendChild(link); link.click(); link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      setNotice("Your data file has been downloaded. Keep it somewhere private: it contains your contact details and messages.");
    } catch (failure) {
      if (failure instanceof AccountError && failure.status === 401) { window.location.replace("/login"); return; }
      setProblem(failure instanceof AccountError && failure.status === 429 ? "You can download your data three times an hour. Please try again later." : problemText(failure));
    } finally { setPassword(""); setBusy(false); }
  }
  return <>
    <h1 className="text-2xl font-semibold">Your data</h1>
    <p className="mt-4 text-sm leading-relaxed">Download a copy of what DWELLGROUND holds about you: your profile, settings, listings, enquiries and their messages, viewings, reports you made, feedback you wrote and your sign-in history. It is a JSON file you can open in any text editor.</p>
    <p className="mt-3 text-sm leading-relaxed">To correct your details, use your <Link href="/account" className="text-emerald-900 underline">account</Link> and listing pages. See <Link href="/privacy" className="text-emerald-900 underline">how long we keep data</Link>.</p>
    {problem && <p role="alert" className="mt-4 text-sm text-red-900">{problem}</p>}
    {notice && <p role="status" className="mt-4 rounded-lg bg-emerald-50 p-3 text-sm text-emerald-950">{notice}</p>}
    {ready && <form onSubmit={event => void submit(event)} className="mt-6 space-y-5" aria-busy={busy}>
      <PasswordOrGoogle id="export-password" goal="privacy" value={password} onChange={setPassword} className={field} />
      <button disabled={busy} className={primary}>{busy ? "Preparing…" : "Download my data"}</button>
    </form>}
    <Link href="/account" className="mt-6 inline-block text-sm text-emerald-900 underline">Back to account</Link>
  </>;
}

export function ReopenPage() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [done, setDone] = useState("");
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true); setProblem("");
    try {
      setDone((await accountMutation<{ message: string }>("closure-reopen", { email, password })).message);
    } catch (failure) { setProblem(problemText(failure)); }
    finally { setPassword(""); setBusy(false); }
  }
  return <>
    <h1 className="text-2xl font-semibold">Reopen a closed account</h1>
    {done ? <>
      <p role="status" className="mt-6 rounded-lg bg-emerald-50 p-4 text-sm text-emerald-950">{done}</p>
      <Link href="/login" className="mt-6 inline-block rounded-lg bg-emerald-900 px-5 py-3 text-sm font-medium text-white">Sign in</Link>
    </> : <>
      <p className="mt-4 text-sm leading-relaxed">Closed your account by mistake? You can reopen it for 30 days after closing, with the email and password you used. After that, your details are removed and it cannot be reopened.</p>
      {problem && <p role="alert" className="mt-4 text-sm text-red-900">{problem}</p>}
      <form onSubmit={event => void submit(event)} className="mt-6 space-y-5" aria-busy={busy}>
        <div><label htmlFor="reopen-email" className="block text-sm font-medium">Email</label><input id="reopen-email" type="email" autoComplete="email" required maxLength={254} value={email} onChange={event => setEmail(event.target.value)} className={field} /></div>
        <div><label htmlFor="reopen-password" className="block text-sm font-medium">Password</label><PasswordInput id="reopen-password" autoComplete="current-password" required maxLength={128} value={password} onChange={event => setPassword(event.target.value)} className={field} /></div>
        <button disabled={busy} className={primary}>{busy ? "Reopening…" : "Reopen my account"}</button>
      </form>
      <Link href="/login" className="mt-6 inline-block text-sm text-emerald-900 underline">Back to sign in</Link>
    </>}
  </>;
}
