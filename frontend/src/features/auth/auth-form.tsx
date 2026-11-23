"use client";

import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";

import { AccountError, accountMutation, currentAccount, type Account } from "@/lib/auth-api";
import { PasswordInput } from "@/components/password-input";
import { GoogleOutcome, GoogleSignIn } from "@/features/auth/google";

const inputStyle = "mt-2 w-full rounded-lg border border-stone-300 px-3 py-3 text-base outline-none focus:border-emerald-800 focus:ring-2 focus:ring-emerald-800/20 disabled:opacity-60";

export function AuthForm({ mode, landlord = false }: { mode: "register" | "login"; landlord?: boolean }) {
  const registering = mode === "register";
  // The goal is a page choice only: it is never sent to the server and grants nothing.
  const [listing, setListing] = useState(landlord);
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
      <h1 className="text-2xl font-semibold">{registering ? "Create your account" : "Sign in"}</h1>
      <p className="mt-3 text-sm leading-relaxed text-stone-600">
        {registering ? "Start with your name, email, and a strong password." : "Welcome back to DWELLGROUND."}
      </p>
      <GoogleOutcome />
      <GoogleSignIn landlord={listing} />
      <form onSubmit={submit} className="mt-6 space-y-5" aria-busy={busy}>
        {registering && (
          <fieldset className="rounded-lg border border-stone-200 p-4">
            <legend className="px-1 text-sm font-medium">What would you like to do?</legend>
            <label className="mt-1 flex items-start gap-3 text-sm">
              <input type="radio" name="goal" checked={!listing} onChange={() => setListing(false)} disabled={busy} className="mt-1 size-4 shrink-0 accent-emerald-900" />
              <span><span className="font-medium">Rent a home</span><span className="block text-stone-600">Search rentals, save them and contact owners.</span></span>
            </label>
            <label className="mt-3 flex items-start gap-3 text-sm">
              <input type="radio" name="goal" checked={listing} onChange={() => setListing(true)} disabled={busy} className="mt-1 size-4 shrink-0 accent-emerald-900" />
              <span><span className="font-medium">List my house for rent</span><span className="block text-stone-600">You can still rent too. Listing is switched on after you verify your email.</span></span>
            </label>
          </fieldset>
        )}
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
          <label htmlFor="account-password" className="block text-sm font-medium">Password</label>
          <PasswordInput id="account-password" name="password" autoComplete={registering ? "new-password" : "current-password"} required minLength={registering ? 15 : 1} maxLength={128} disabled={busy} aria-describedby={registering ? "password-help" : undefined} className={inputStyle} />
          {registering && <span id="password-help" className="mt-2 block text-xs font-normal text-stone-600">Use 15–128 characters. A long, unique passphrase works well.</span>}
        </div>
        {!registering && (
          <label className="block text-sm font-medium">
            Staff authenticator or backup code (staff only)
            <input name="mfa_code" type="text" autoComplete="one-time-code" maxLength={32} disabled={busy} className={inputStyle} />
          </label>
        )}
        {!registering && (
          <label className="flex items-center gap-3 text-sm">
            <input name="remember_me" type="checkbox" disabled={busy} className="size-4 accent-emerald-900" />
            Remember me for up to 30 days
          </label>
        )}
        {error && <p role="alert" className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-900">{error}</p>}
        <button type="submit" disabled={busy} className="w-full rounded-lg bg-emerald-900 px-5 py-3 font-medium text-white hover:bg-emerald-950 focus-visible:outline-2 focus-visible:outline-offset-4 disabled:cursor-wait disabled:opacity-60">
          {busy ? "Please wait…" : registering ? "Create account" : "Sign in"}
        </button>
      </form>
      {registering && <p className="mt-4 text-xs leading-relaxed text-stone-600">By creating an account you agree to the <Link href="/terms" className="text-emerald-900 underline">terms of use</Link> and the <Link href="/privacy" className="text-emerald-900 underline">privacy notice</Link>.</p>}
      {!registering && <Link href="/forgot-password" className="mt-4 inline-block text-sm text-emerald-900 underline">Forgot password?</Link>}
      {!registering && <Link href="/reopen" className="mt-3 block text-sm text-emerald-900 underline">Closed your account? Reopen it within 30 days</Link>}
      {!registering && <p className="mt-3 text-xs text-stone-600">Staff must enter an authenticator or backup code. Remember Me applies to ordinary accounts. Invited staff can <Link href="/staff-setup" className="text-emerald-900 underline">set up an authenticator</Link>.</p>}
      <p className="mt-6 text-sm text-stone-600">
        {registering ? "Already have an account? " : "New to DWELLGROUND? "}
        <Link href={`${registering ? "/login" : "/register"}${goalQuery}`} className="font-medium text-emerald-900 underline underline-offset-4">
          {registering ? "Sign in" : "Create an account"}
        </Link>
      </p>
    </>
  );
}
