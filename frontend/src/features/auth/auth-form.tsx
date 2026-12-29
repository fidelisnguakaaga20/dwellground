"use client";

import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";

import { AccountError, accountMutation, currentAccount, type Account } from "@/lib/auth-api";
import { PasswordInput } from "@/components/password-input";
import { GoogleOutcome, GoogleSignIn } from "@/features/auth/google";

const inputStyle = "mt-1 w-full rounded-lg border border-stone-300 px-3 py-2.5 text-base outline-none focus:border-emerald-800 focus:ring-2 focus:ring-emerald-800/20 disabled:opacity-60";

export function AuthForm({ mode, landlord = false, staff = false }: { mode: "register" | "login"; landlord?: boolean; staff?: boolean }) {
  const registering = mode === "register";
  // The goal comes only from the link the person followed (?for=landlord). It is never
  // sent to the server and grants nothing; anyone can list a house later from their account.
  const listing = landlord;
  const goalQuery = listing ? "?for=landlord" : "";
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [received, setReceived] = useState(false);
  const [alreadySignedIn, setAlreadySignedIn] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    void currentAccount(controller.signal).then(() => {
      if (!controller.signal.aborted) setAlreadySignedIn(true);
    }).catch(() => {
      // Anonymous or unavailable checks leave authentication to the backend.
      // Never clear an existing cookie or sign someone out automatically.
    });
    return () => controller.abort();
  }, []);

  async function signOut() {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      await accountMutation("logout", {});
      window.location.replace("/login");
    } catch (failure) {
      if (failure instanceof AccountError && failure.status === 401) {
        window.location.replace("/login");
        return;
      }
      setError("Unable to sign out. Please try again.");
      setBusy(false);
    }
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const data = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    try {
      const credentials = { email: String(data.get("email") ?? ""), password: String(data.get("password") ?? "") };
      if (registering) {
        await accountMutation<{ message: string }>("register", {
          ...credentials, full_name: String(data.get("full_name") ?? ""),
        });
        setReceived(true);
      } else {
        const code = String(data.get("mfa_code") ?? "").trim();
        await accountMutation<Account>("login", { ...credentials, remember_me: data.get("remember_me") === "on", ...(code ? { mfa_code: code } : {}) });
        // A full navigation avoids retaining another account's client-side state.
        window.location.replace(landlord ? "/account/landlord" : "/account");
      }
    } catch (failure) {
      if (failure instanceof AccountError && failure.status === 409) {
        // A different tab can authenticate after this page's initial check.
        setAlreadySignedIn(true);
      } else {
        setError(failure instanceof AccountError ? failure.message : "Unable to connect. Please try again.");
      }
    } finally {
      setBusy(false);
    }
  }

  if (alreadySignedIn) {
    return (
      <div aria-busy={busy}>
        <h1 className="text-2xl font-semibold">You’re already signed in</h1>
        <p className="mt-4 leading-relaxed text-stone-600">This browser has an active session. Continue to your account, or sign out to use another account.</p>
        <a href={landlord ? "/account/landlord" : "/account"} className="mt-6 inline-block rounded-lg bg-emerald-900 px-5 py-3 font-medium text-white focus-visible:outline-2 focus-visible:outline-offset-4">Continue to your account</a>
        <button type="button" onClick={() => void signOut()} disabled={busy} className="mt-4 block rounded-lg border border-stone-300 px-5 py-3 text-sm focus-visible:outline-2 focus-visible:outline-offset-4 disabled:opacity-60">{busy ? "Please wait…" : "Sign out to use another account"}</button>
        {error && <p role="alert" className="mt-4 text-sm text-red-900">{error}</p>}
      </div>
    );
  }

  if (received) {
    return (
      <div>
        <h1 className="text-2xl font-semibold">Registration received</h1>
        <p role="status" className="mt-4 leading-relaxed text-stone-600">
          You can try signing in with your email and password. If you already have an account, use its existing password.
        </p>
        {listing && (
          <div className="mt-5 rounded-lg bg-stone-50 p-4 text-sm leading-relaxed">
            <h2 className="font-semibold">Next steps to list your house</h2>
            <ol className="mt-2 list-decimal space-y-1 pl-5">
              <li>Verify your email with the link we send you.</li>
              <li>Sign in.</li>
              <li>Choose “List a house for rent” and describe your property. It stays private until it is checked.</li>
            </ol>
          </div>
        )}
        <Link href="/verify-email" className="mt-4 block text-sm text-emerald-900 underline">Request a verification link</Link>
        <Link href={`/login${goalQuery}`} className="mt-6 inline-block rounded-lg bg-emerald-900 px-5 py-3 font-medium text-white focus-visible:outline-2 focus-visible:outline-offset-4">
          Continue to sign in
        </Link>
      </div>
    );
  }

  return (
    <>
      <h1 className="text-2xl font-semibold">{registering ? "Create your account" : staff ? "Staff sign in" : "Sign in"}</h1>
      {staff ? <p className="mt-2 text-sm text-stone-600">For DWELLGROUND staff. Enter the code from your authenticator app or one backup code.</p> : <p className="mt-2 text-sm text-stone-600">
        {registering && listing && "Then you can list your house. "}
        {registering ? "Already have an account? " : "New to DWELLGROUND? "}
        <Link href={`${registering ? "/login" : "/register"}${goalQuery}`} className="font-medium text-emerald-900 underline underline-offset-4">
          {registering ? "Sign in" : "Create an account"}
        </Link>
      </p>}
      {!staff && <GoogleOutcome />}
      {!staff && <GoogleSignIn landlord={listing} />}
      <form onSubmit={submit} className="mt-4 space-y-2.5" aria-busy={busy}>
        {registering && (
          <label className="block text-sm font-medium">
            Full name
            <input name="full_name" autoComplete="name" required minLength={2} maxLength={100} disabled={busy} className={inputStyle} />
          </label>
        )}
        <label className="block text-sm font-medium">
          Email address
          <input name="email" type="email" autoComplete="username" required maxLength={254} disabled={busy} className={inputStyle} />
        </label>
        <div>
          <p className="flex items-baseline justify-between gap-3">
            <label htmlFor="account-password" className="text-sm font-medium">Password</label>
            {registering && <span id="password-help" className="text-xs text-stone-600">At least 8 characters</span>}
          </p>
          <PasswordInput id="account-password" name="password" autoComplete={registering ? "new-password" : "current-password"} required minLength={registering ? 8 : 1} maxLength={128} disabled={busy} aria-describedby={registering ? "password-help" : undefined} className={inputStyle} />
        </div>
        {staff && (
          <label className="block text-sm font-medium">
            Staff authenticator or backup code
            <input name="mfa_code" type="text" autoComplete="one-time-code" maxLength={32} disabled={busy} className={inputStyle} />
          </label>
        )}
        {!registering && !staff && (
          <div>
            <label className="flex items-center gap-3 text-sm">
              {/* SRS-A-006: ticked by default; untick on a shared phone or computer. */}
              <input name="remember_me" type="checkbox" defaultChecked disabled={busy} aria-describedby="remember-help" className="size-4 accent-emerald-900" />
              Remember me for up to 30 days
            </label>
            <p id="remember-help" className="ml-7 text-xs text-stone-600">Untick on a shared phone or computer.</p>
          </div>
        )}
        {error && <p role="alert" className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-900">{error}</p>}
        <button type="submit" disabled={busy} className="w-full rounded-lg bg-emerald-900 px-5 py-3 font-medium text-white hover:bg-emerald-950 focus-visible:outline-2 focus-visible:outline-offset-4 disabled:cursor-wait disabled:opacity-60">
          {busy ? "Please wait…" : registering ? "Create account" : "Sign in"}
        </button>
      </form>
      {registering && <p className="mt-3 text-xs leading-relaxed text-stone-600">By creating an account you agree to the <Link href="/terms" className="text-emerald-900 underline">terms of use</Link> and the <Link href="/privacy" className="text-emerald-900 underline">privacy notice</Link>.</p>}
      {!registering && !staff && <p className="mt-3 flex flex-wrap gap-x-2 gap-y-1 text-sm">
        <Link href="/forgot-password" className="text-emerald-900 underline">Forgot password?</Link>
        <span aria-hidden="true" className="text-stone-400">·</span>
        <Link href="/reopen" className="text-emerald-900 underline">Reopen account</Link>
        <span aria-hidden="true" className="text-stone-400">·</span>
        <Link href="/login?staff=1" className="text-stone-600 underline">Staff</Link>
      </p>}
      {staff && <p className="mt-3 text-sm text-stone-600">New staff member? <Link href="/staff-setup" className="text-emerald-900 underline">Set up an authenticator</Link>. Not staff? <Link href="/login" className="text-emerald-900 underline">Normal sign in</Link>.</p>}
    </>
  );
}
