"use client";

import { passwordField, PasswordOrGoogle, useGoogleStatus } from "@/features/auth/google";

import Link from "next/link";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { AccountError, accountMutation, currentAccount, type Account } from "@/lib/auth-api";

type PhoneStatus = {
  verified_phone: string | null;
  pending_phone: string | null;
  expires_at: string | null;
  attempts_remaining: number;
  sms_available?: boolean;
  confirm_needed?: boolean;
};

const inputStyle = "mt-2 w-full rounded-lg border border-stone-300 px-3 py-3 text-base focus:border-emerald-800 focus:ring-2 focus:ring-emerald-800/20 disabled:opacity-60";
const buttonStyle = "w-full rounded-lg bg-emerald-900 px-5 py-3 font-medium text-white focus-visible:outline-2 focus-visible:outline-offset-4 disabled:opacity-60";

async function phoneStatus(signal?: AbortSignal): Promise<PhoneStatus> {
  const response = await fetch("/api/v1/auth/phone-verification", { credentials: "same-origin", cache: "no-store", signal });
  if (!response.ok) throw new AccountError(response.status, "Unable to load phone verification. Please sign in or try again.");
  return response.json() as Promise<PhoneStatus>;
}

export function PhoneVerificationView() {
  const [account, setAccount] = useState<Account | null>(null);
  const [status, setStatus] = useState<PhoneStatus | null>(null);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const google = useGoogleStatus();

  const load = useCallback(async (signal?: AbortSignal) => {
    try {
      const [profile, state] = await Promise.all([currentAccount(signal), phoneStatus(signal)]);
      if (signal?.aborted) return;
      setAccount(profile);
      setStatus(state);
    } catch (failure) {
      if (signal?.aborted) return;
      if (failure instanceof AccountError && failure.status === 401) {
        setAccount(null);
        setStatus(null);
        window.location.replace("/login");
      } else setError("Unable to load phone verification. Please try again.");
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void Promise.resolve().then(() => load(controller.signal));
    const refresh = () => { void load(controller.signal); };
    window.addEventListener("focus", refresh);
    window.addEventListener("pageshow", refresh);
    return () => {
      controller.abort();
      window.removeEventListener("focus", refresh);
      window.removeEventListener("pageshow", refresh);
    };
  }, [load]);

  const googleOnly = google?.has_password === false;

  async function submit(event: FormEvent<HTMLFormElement>, confirm: boolean) {
    event.preventDefault();
    if (busy) return;
    const form = event.currentTarget;
    const data = new FormData(form);
    setBusy(true);
    setError("");
    setMessage("");
    try {
      const payload = confirm ? { code: String(data.get("code") ?? "") } : { phone: String(data.get("phone") ?? ""), ...passwordField(String(data.get("password") ?? "")) };
      const result = await accountMutation<{ message: string }>(`phone-verification/${confirm ? "confirm" : "request"}`, payload);
      setMessage(result.message);
    } catch (failure) {
      setError(failure instanceof AccountError ? failure.message : "Unable to connect. Please try again.");
    } finally {
      form.reset();
      await load();
      setBusy(false);
    }
  }

  return (
    <>
      <h1 className="text-2xl font-semibold">Verify your phone</h1>
      {error && <p role="alert" className="mt-4 text-sm text-red-900">{error}</p>}
      {message && <p role="status" className="mt-4 rounded-lg bg-emerald-50 p-4 text-sm">{message}</p>}
      {!account || !status ? <div className="mt-6"><p>{error ? "Verification unavailable." : "Loading account…"}</p>{error && <button onClick={() => void load()} className="mt-4 underline">Try again</button>}</div> : !account.email_verified ? (
        <p className="mt-6 text-sm">Verify your email first, then return here. <Link href="/verify-email" className="text-emerald-900 underline">Verify email</Link></p>
      ) : status.verified_phone ? (
        <div className="mt-6 space-y-3 text-sm"><p className="font-medium">Phone verified: {status.verified_phone}</p><p>Changing a verified number is not available yet.</p></div>
      ) : (
        <>
          <p id="phone-help" className="mt-4 text-sm leading-relaxed text-stone-600">{status.sms_available ? "Enter your Nigerian mobile number. We will text you an 8-digit code." : "Confirming a phone by text message is not available yet, so contacting owners will open later. For now only test numbers (+447700900000 to +447700900999) work."}</p>
          {status.pending_phone && (
            <form onSubmit={(event) => void submit(event, true)} className="mt-6 space-y-4" aria-busy={busy}>
              <p className="text-sm">Pending number: {status.pending_phone}. The code expires at {new Date(status.expires_at!).toLocaleTimeString()} and has {status.attempts_remaining} attempts remaining.</p>
              <label className="block text-sm font-medium">Verification code<input name="code" type="text" inputMode="numeric" autoComplete="one-time-code" required minLength={8} maxLength={8} pattern="[0-9]{8}" disabled={busy} className={inputStyle} /></label>
              <button type="submit" disabled={busy} className={buttonStyle}>{busy ? "Please wait…" : "Confirm phone"}</button>
            </form>
          )}
          <form onSubmit={(event) => void submit(event, false)} className="mt-6 space-y-4 border-t border-stone-200 pt-6" aria-busy={busy}>
            {status.confirm_needed !== false && (
              // Decision 234: asked only when the sign-in is not recent, and before anything else.
              <div className="space-y-3 rounded-lg bg-amber-50 p-4">
                <p className="font-medium">First, confirm it’s you</p>
                <p className="text-sm text-stone-700">{googleOnly ? "You signed in a while ago. For your safety, tap the button to confirm it’s you. Then you can type your number." : "You signed in a while ago. For your safety, confirm it’s you, then request your code."}</p>
                <PasswordOrGoogle id="phone-password" goal="phone" name="password" disabled={busy} className={inputStyle} />
              </div>
            )}
            {/* A Google-only account has nothing to type until Google confirms it (decision 234). */}
            {!(googleOnly && status.confirm_needed !== false) && <>
            <label className="block text-sm font-medium">Phone number<input name="phone" type="tel" autoComplete="off" placeholder={status.sms_available ? "0803 123 4567" : "+447700900123"} defaultValue={status.pending_phone ?? ""} required maxLength={40} aria-describedby="phone-help" disabled={busy} className={inputStyle} /></label>
            <p className="text-xs text-stone-600">Requesting another code replaces the earlier code. Wait at least 60 seconds between requests.</p>
            <button type="submit" disabled={busy} className={buttonStyle}>{busy ? "Please wait…" : status.pending_phone ? "Request another code" : "Request code"}</button>
            </>}
          </form>
        </>
      )}
      <Link href="/account" className="mt-6 inline-block text-sm text-emerald-900 underline">Back to account</Link>
    </>
  );
}
