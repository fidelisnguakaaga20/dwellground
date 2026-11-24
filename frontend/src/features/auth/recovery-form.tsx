"use client";

import { PasswordInput } from "@/components/password-input";

import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent } from "react";

import { AccountError, accountMutation } from "@/lib/auth-api";

const inputStyle = "mt-2 w-full rounded-lg border border-stone-300 px-3 py-3 text-base focus:border-emerald-800 focus:ring-2 focus:ring-emerald-800/20 disabled:opacity-60";
const buttonStyle = "w-full rounded-lg bg-emerald-900 px-5 py-3 font-medium text-white focus-visible:outline-2 focus-visible:outline-offset-4 disabled:opacity-60";

export function RecoveryForm({ mode }: { mode: "verify" | "forgot" | "reset" }) {
  const [token, setToken] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [complete, setComplete] = useState(false);
  const capturedToken = useRef<string | null>(null);

  useEffect(() => {
    // Read once after hydration, erase from the address bar, and retain in memory
    // only. GET/navigation/link scanners never consume a challenge.
    let active = true;
    const readLink = () => {
      const fragment = new URLSearchParams(window.location.hash.slice(1)).get("token");
      if (fragment !== null || capturedToken.current === null) capturedToken.current = fragment ?? "";
      const captured = capturedToken.current;
      window.history.replaceState(null, "", window.location.pathname);
      void Promise.resolve(captured).then((value) => {
        if (!active) return;
        setToken(value);
        setComplete(false);
        setError("");
        setMessage("");
      });
    };
    readLink();
    window.addEventListener("hashchange", readLink);
    return () => { active = false; window.removeEventListener("hashchange", readLink); };
  }, []);

  const confirming = mode === "reset" || (mode === "verify" && Boolean(token));
  const title = mode === "forgot" ? "Forgot your password?" : mode === "reset" ? "Reset your password" : "Verify your email";

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const data = new FormData(event.currentTarget);
    const form = event.currentTarget;
    setError("");
    setMessage("");
    if (mode === "reset" && data.get("password") !== data.get("confirmation")) {
      setError("The passwords must match.");
      return;
    }
    setBusy(true);
    try {
      const path = mode === "forgot" ? "password-reset/request" : mode === "reset" ? "password-reset/confirm" : confirming ? "email-verification/confirm" : "email-verification/request";
      const payload = confirming ? { token, ...(mode === "reset" ? { password: String(data.get("password") ?? "") } : {}) } : { email: String(data.get("email") ?? "") };
      const result = await accountMutation<{ message: string }>(path, payload);
      setMessage(result.message);
      setComplete(true);
      if (confirming) setToken("");
      form.reset();
    } catch (failure) {
      setError(failure instanceof AccountError ? failure.message : "Unable to connect. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <h1 className="text-2xl font-semibold">{title}</h1>
      <p className="mt-3 text-sm leading-relaxed text-stone-600">
        {mode === "forgot" ? "Request a reset link using your account email." : mode === "reset" ? "Choose a new password. This signs your account out on every device." : "Confirm your email with a link, or request a new one below."}
      </p>
      {mode !== "reset" && <aside role="note" aria-label="Local email delivery" className="mt-4 rounded-lg border border-amber-200 bg-amber-50 p-4 text-sm leading-relaxed text-amber-950">Email delivery is in test mode. Nothing is sent to Gmail or other real inboxes. Only accounts using example.com, example.net or example.org receive a local test message. <Link href="/test-email-help" className="font-medium underline">I can’t find the email — show me how</Link></aside>}
      {token === null ? <p role="status" className="mt-6">Loading form…</p> : complete ? <p role="status" className="mt-6 rounded-lg bg-emerald-50 p-4 text-sm">{message}</p> : mode === "reset" && !token ? (
        <p role="alert" className="mt-6 text-sm text-red-900">This link is missing. Request a new reset link.</p>
      ) : (
        <form onSubmit={submit} className="mt-6 space-y-5" aria-busy={busy}>
          {!confirming && <label className="block text-sm font-medium">Email address<input name="email" type="email" autoComplete="email" required maxLength={254} disabled={busy} className={inputStyle} /></label>}
          {mode === "reset" && <>
            <div><label htmlFor="new-password" className="text-sm font-medium">New password</label><PasswordInput id="new-password" name="password" autoComplete="new-password" required minLength={8} maxLength={128} disabled={busy} aria-describedby="reset-help" revealLabel="new password" className={inputStyle} /><p id="reset-help" className="mt-2 text-xs text-stone-600">Use at least 8 characters. Avoid common passwords.</p></div>
            <div><label htmlFor="confirm-password" className="text-sm font-medium">Confirm new password</label><PasswordInput id="confirm-password" name="confirmation" autoComplete="new-password" required minLength={8} maxLength={128} disabled={busy} revealLabel="password confirmation" className={inputStyle} /></div>
          </>}
          {error && <p role="alert" className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-900">{error}</p>}
          <button type="submit" disabled={busy} className={buttonStyle}>{busy ? "Please wait…" : mode === "reset" ? "Reset password" : confirming ? "Confirm email" : "Request link"}</button>
        </form>
      )}
      <div className="mt-6 flex flex-wrap gap-4 text-sm text-emerald-900">
        <Link href="/login" className="underline underline-offset-4">Sign in</Link>
        {mode !== "forgot" && <Link href="/forgot-password" className="underline underline-offset-4">Request a reset link</Link>}
        {mode === "verify" && <a href="/verify-email" className="underline underline-offset-4">Request a verification link</a>}
        {mode === "verify" && complete && <Link href="/account" className="underline underline-offset-4">View account</Link>}
      </div>
    </>
  );
}
