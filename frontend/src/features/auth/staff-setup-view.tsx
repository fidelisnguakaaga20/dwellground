"use client";

import { PasswordInput } from "@/components/password-input";

import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";

import { AccountError, accountMutation } from "@/lib/auth-api";

type Setup = { enrollment_id: string; secret: string; provisioning_uri: string; expires_at: string };
const inputStyle = "mt-2 w-full rounded-lg border border-stone-300 px-3 py-3 text-base focus:ring-2 focus:ring-emerald-800/20 disabled:opacity-60";
const buttonStyle = "w-full rounded-lg bg-emerald-900 px-5 py-3 font-medium text-white focus-visible:outline-2 focus-visible:outline-offset-4 disabled:opacity-60";

export function StaffSetupView() {
  const [setup, setSetup] = useState<Setup | null>(null);
  const [codes, setCodes] = useState<string[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [linkToken, setLinkToken] = useState("");
  useEffect(() => {
    // The emailed link carries the token in the fragment, which is never sent to servers.
    const token = new URLSearchParams(window.location.hash.slice(1)).get("token");
    if (token) {
      // eslint-disable-next-line react-hooks/set-state-in-effect -- read once from the URL fragment
      setLinkToken(token);
      window.history.replaceState(null, "", window.location.pathname);
    }
  }, []);
  useEffect(() => {
    const clearSecrets = () => { setSetup(null); setCodes(null); };
    const restore = (event: PageTransitionEvent) => { if (event.persisted) clearSecrets(); };
    window.addEventListener("pagehide", clearSecrets);
    window.addEventListener("pageshow", restore);
    return () => { window.removeEventListener("pagehide", clearSecrets); window.removeEventListener("pageshow", restore); };
  }, []);

  async function start(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const form = event.currentTarget;
    const data = new FormData(form);
    setBusy(true);
    setError("");
    try {
      setSetup(await accountMutation<Setup>("mfa/enrollment/start", {
        email: String(data.get("email") ?? ""), password: String(data.get("password") ?? ""), bootstrap_token: String(data.get("bootstrap_token") ?? ""),
      }));
    } catch (failure) {
      setError(failure instanceof AccountError ? failure.message : "Unable to connect. Please try again.");
    } finally {
      form.reset();
      setBusy(false);
    }
  }

  async function confirm(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || !setup) return;
    const form = event.currentTarget;
    const data = new FormData(form);
    setBusy(true);
    setError("");
    try {
      const result = await accountMutation<{ backup_codes: string[] }>("mfa/enrollment/confirm", { enrollment_id: setup.enrollment_id, code: String(data.get("code") ?? "") });
      setCodes(result.backup_codes);
      setSetup(null);
    } catch (failure) {
      setError(failure instanceof AccountError ? failure.message : "Unable to connect. Please try again.");
    } finally {
      form.reset();
      setBusy(false);
    }
  }

  return (
    <>
      <h1 className="text-2xl font-semibold">Set up staff MFA</h1>
      {error && <p role="alert" className="mt-4 text-sm text-red-900">{error}</p>}
      {codes ? (
        <div className="mt-6 space-y-4">
          <p role="status">Authenticator confirmed. Save these single-use backup codes in a secure place. They are shown only now.</p>
          <ul aria-label="Backup codes" className="space-y-2 break-all rounded-lg bg-stone-50 p-4 font-mono text-sm">{codes.map((code) => <li key={code}>{code}</li>)}</ul>
          <Link href="/account" onClick={() => setCodes(null)} className="inline-block text-emerald-900 underline">I have saved my codes — continue</Link>
        </div>
      ) : setup ? (
        <div className="mt-6 space-y-4">
          <p className="text-sm">In your authenticator app, add a time-based account named DWELLGROUND using this setup key. Treat the key as a password. Setup expires in 15 minutes.</p>
          <p className="break-all rounded-lg bg-stone-50 p-4 font-mono text-sm" aria-label="Authenticator setup key">{setup.secret}</p>
          <form onSubmit={confirm} className="space-y-4" aria-busy={busy}>
            <label className="block text-sm font-medium">Authenticator code<input name="code" inputMode="numeric" autoComplete="one-time-code" required pattern="[0-9]{6}" minLength={6} maxLength={6} disabled={busy} className={inputStyle} /></label>
            <button type="submit" disabled={busy} className={buttonStyle}>{busy ? "Please wait…" : "Confirm authenticator"}</button>
          </form>
          <button onClick={() => { setSetup(null); setError(""); }} disabled={busy} className="text-sm underline">Restart setup</button>
        </div>
      ) : (
        <>
          <p className="mt-4 text-sm leading-relaxed text-stone-600">{linkToken ? "Your invitation link is filled in. " : "Use your staff invitation. "}New staff choose their password here (at least 15 characters). If your authenticator was reset, use your existing password. This page cannot create staff accounts or assign roles. Sign out first if you already have a session.</p>
          <form onSubmit={start} className="mt-6 space-y-4" aria-busy={busy}>
            <label className="block text-sm font-medium">Staff email<input name="email" type="email" autoComplete="username" required maxLength={254} disabled={busy} className={inputStyle} /></label>
            <div><label htmlFor="staff-password" className="block text-sm font-medium">Password</label><PasswordInput id="staff-password" name="password" autoComplete={linkToken ? "new-password" : "current-password"} required maxLength={128} disabled={busy} className={inputStyle} /></div>
            <div><label htmlFor="staff-activation" className="block text-sm font-medium">Activation token</label><PasswordInput id="staff-activation" name="bootstrap_token" key={linkToken} defaultValue={linkToken} autoComplete="off" required minLength={43} maxLength={43} disabled={busy} revealLabel="activation token" className={inputStyle} /></div>
            <button type="submit" disabled={busy} className={buttonStyle}>{busy ? "Please wait…" : "Start authenticator setup"}</button>
          </form>
        </>
      )}
      <Link href="/login" className="mt-6 inline-block text-sm text-emerald-900 underline">Back to sign in</Link>
    </>
  );
}
