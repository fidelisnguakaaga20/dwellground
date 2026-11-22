"use client";

import Link from "next/link";
import { NoticeLink } from "@/features/notice/notices";
import { StayQuestion } from "@/features/stays/stay-question";
import { SHOW_SHORT_STAYS } from "@/lib/features";
import { useCallback, useEffect, useState } from "react";

import { AccountError, accountMutation, currentAccount, type Account } from "@/lib/auth-api";

export function AccountView() {
  const [account, setAccount] = useState<Account | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const staff = account?.roles.some((role) => !["tenant", "landlord"].includes(role)) ?? false;

  const refresh = useCallback(async (signal?: AbortSignal) => {
    try {
      const profile = await currentAccount(signal);
      setAccount(profile);
      setError("");
    } catch (failure) {
      if (signal?.aborted) return;
      if (failure instanceof AccountError && failure.status === 401) {
        setAccount(null);
        window.location.replace("/login");
      } else {
        setError("Unable to load your account. Please try again.");
      }
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    // Subscribe to the asynchronous response; do not synchronously update state
    // during effect setup. The HTML shell never contains a private profile.
    void currentAccount(controller.signal).then((profile) => {
      if (controller.signal.aborted) return;
      setAccount(profile);
      setError("");
    }).catch((failure: unknown) => {
      if (controller.signal.aborted) return;
      if (failure instanceof AccountError && failure.status === 401) {
        setAccount(null);
        window.location.replace("/login");
      } else {
        setError("Unable to load your account. Please try again.");
      }
    });
    const revisit = () => { void refresh(controller.signal); };
    window.addEventListener("pageshow", revisit);
    window.addEventListener("focus", revisit);
    return () => {
      controller.abort();
      window.removeEventListener("pageshow", revisit);
      window.removeEventListener("focus", revisit);
    };
  }, [refresh]);

  async function signOut(all: boolean) {
    setBusy(true);
    setError("");
    try {
      await accountMutation(all ? "logout-all" : "logout", {});
      setAccount(null);
      window.location.replace("/login");
    } catch (failure) {
      if (failure instanceof AccountError && failure.status === 401) {
        setAccount(null);
        window.location.replace("/login");
        return;
      }
      setError("Unable to sign out. Please try again.");
      setBusy(false);
    }
  }

  return (
    <>
      <h1 className="text-2xl font-semibold">Your account</h1>
      {error && <p role="alert" className="mt-4 text-sm text-red-900">{error}</p>}
      {!account ? (
        <div className="mt-6">
          <p role="status">{error ? "Account unavailable." : "Loading your account…"}</p>
          {error && <button onClick={() => void refresh()} className="mt-4 font-medium underline">Try again</button>}
        </div>
      ) : (
        <>
          <dl className="mt-6 space-y-5">
            <div><dt className="text-sm text-stone-600">Name</dt><dd className="mt-1 break-words font-medium">{account.full_name}</dd></div>
            <div><dt className="text-sm text-stone-600">Email address</dt><dd className="mt-1 break-all">{account.email}</dd></div>
            <div><dt className="text-sm text-stone-600">Verification</dt><dd className="mt-1 text-sm">Email {account.email_verified ? "verified" : "unverified"} · Phone {account.phone_verified ? "verified" : "unverified"}</dd></div>
          </dl>
          {!staff && !account.email_verified && <Link href="/verify-email" className="mt-5 inline-block text-sm text-emerald-900 underline">Verify your email</Link>}
          {!staff && <Link href="/verify-phone" className="mt-5 block text-sm text-emerald-900 underline">{account.phone_verified ? "View verified phone" : "Verify your phone"}</Link>}
          {!staff && <NoticeLink />}
          <Link href="/account/security" className="mt-4 block text-sm text-emerald-900 underline">Account security</Link>
          {!staff && <Link href={account.roles.includes("landlord") ? "/landlord/properties" : "/account/landlord"} className="mt-4 block text-sm text-emerald-900 underline">{account.roles.includes("landlord") ? "My property drafts" : "List a house for rent"}</Link>}
          <Link href="/account/privacy" className="mt-4 block text-sm text-emerald-900 underline">Your data and privacy</Link>
          {!staff && <Link href="/account/closure" className="mt-4 block text-sm text-red-900 underline">Request account closure</Link>}
          {!staff && (
            <nav aria-label="Renting" className="mt-6 rounded-lg bg-stone-50 p-4">
              <h2 className="text-sm font-semibold text-stone-700">Renting</h2>
              <ul className="mt-2 space-y-3 text-sm">
                <li><Link href="/listings" className="text-emerald-900 underline">Browse rentals</Link></li>
                {account.roles.includes("tenant") && <li><Link href="/account/saved-listings" className="text-emerald-900 underline">Saved rentals</Link></li>}
                <li><Link href="/account/enquiries" className="text-emerald-900 underline">Enquiries</Link></li>
                <li><Link href="/account/viewings" className="text-emerald-900 underline">Viewings</Link></li>
                <li><Link href="/account/reports" className="text-emerald-900 underline">Your reports</Link></li>
                <li><Link href="/areas" className="text-emerald-900 underline">Explore areas</Link></li>
              </ul>
            </nav>
          )}
          {!staff && SHOW_SHORT_STAYS && <StayQuestion />}
          <div className="mt-6 flex flex-wrap gap-3" aria-busy={busy}>
            <button onClick={() => void signOut(false)} disabled={busy} className="rounded-lg bg-emerald-900 px-5 py-3 text-sm font-medium text-white focus-visible:outline-2 focus-visible:outline-offset-4 disabled:opacity-60">{busy ? "Please wait…" : "Sign out"}</button>
            <button onClick={() => void signOut(true)} disabled={busy} className="rounded-lg border border-stone-300 px-4 py-3 text-sm focus-visible:outline-2 focus-visible:outline-offset-4 disabled:opacity-60">Sign out everywhere</button>
          </div>
        </>
      )}
    </>
  );
}
