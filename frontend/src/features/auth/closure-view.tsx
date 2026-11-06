"use client";

import { PasswordInput } from "@/components/password-input";

import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";

import { AccountError, accountMutation, currentAccount } from "@/lib/auth-api";

export function ClosureView() {
  const [eligible, setEligible] = useState<boolean | null>(null);
  const [password, setPassword] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    const load = async () => {
      try {
        const account = await currentAccount(controller.signal);
        if (!controller.signal.aborted) {
          setEligible(account.roles.length > 0 && account.roles.every((role) => ["tenant", "landlord"].includes(role)));
          setError("");
        }
      } catch (failure) {
        if (controller.signal.aborted) return;
        setEligible(null);
        if (failure instanceof AccountError && failure.status === 401) window.location.replace("/login");
        else setError("Unable to check your account. Reload to try again.");
      }
    };
    void load();
    const hide = () => { setPassword(""); setConfirmation(""); setEligible(null); };
    window.addEventListener("pagehide", hide);
    window.addEventListener("pageshow", load);
    return () => { controller.abort(); window.removeEventListener("pagehide", hide); window.removeEventListener("pageshow", load); };
  }, []);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const result = await accountMutation<{ message: string }>("closure-request", { password, confirmation });
      setMessage(result.message);
      setEligible(null);
    } catch (failure) {
      if (failure instanceof AccountError && failure.status === 401) { window.location.replace("/login"); return; }
      setError(failure instanceof Error ? failure.message : "Unable to submit your request. Please try again.");
    } finally { setPassword(""); setBusy(false); }
  }

  return <>
    <h1 className="text-2xl font-semibold">Request account closure</h1>
    {message ? <>
      <p role="status" className="mt-6 rounded-lg bg-stone-50 p-4 text-sm leading-relaxed">{message}</p>
      <Link href="/login" className="mt-6 inline-block text-sm text-emerald-900 underline">Back to sign in</Link>
    </> : <>
      <p className="mt-5 text-sm leading-relaxed">Requesting closure immediately closes account access, signs you out on every device and archives your listing drafts.</p>
      <p className="mt-3 text-sm leading-relaxed">Changed your mind? You can <Link href="/reopen" className="text-emerald-900 underline">reopen the account</Link> with your email and password for 30 days. After that, your name, contact details, messages and sign-in data are removed; records that other people or reviews depend on stay without them. Want a copy first? <Link href="/account/privacy" className="text-emerald-900 underline">Download your data</Link>. See the <Link href="/privacy" className="text-emerald-900 underline">retention schedule</Link>.</p>
      {error && <p role="alert" className="mt-4 text-sm text-red-900">{error}</p>}
      {eligible === null ? <p className="mt-6" role="status">{error ? "Account unavailable." : "Checking your account…"}</p> : !eligible ? <p className="mt-6 text-sm">Staff closure requires a separate approved process and is not available here.</p> : <form onSubmit={(event) => void submit(event)} className="mt-6 space-y-5" aria-busy={busy}>
        <div><label htmlFor="closure-password" className="block text-sm font-medium">Current password</label><PasswordInput id="closure-password" autoComplete="current-password" required maxLength={128} value={password} onChange={(event) => setPassword(event.target.value)} className="mt-2 w-full rounded-lg border border-stone-300 px-3 py-3" /></div>
        <div><label htmlFor="closure-confirmation" className="block text-sm font-medium">Type CLOSE to confirm</label><input id="closure-confirmation" autoComplete="off" required pattern="CLOSE" value={confirmation} onChange={(event) => setConfirmation(event.target.value)} className="mt-2 w-full rounded-lg border border-stone-300 px-3 py-3" /></div>
        <button disabled={busy} className="w-full rounded-lg bg-red-900 px-5 py-3 text-sm font-medium text-white focus-visible:outline-2 focus-visible:outline-offset-4 disabled:opacity-60">{busy ? "Submitting…" : "Request closure and sign out"}</button>
      </form>}
      <Link href="/account" className="mt-6 inline-block text-sm text-emerald-900 underline">Back to account</Link>
    </>}
  </>;
}
