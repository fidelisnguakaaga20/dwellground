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
      window.location.replace(staff ? "/login?staff=1" : "/login");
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

  const landlord = account?.roles.includes("landlord") ?? false;
  return (
    <>
      <h1 className="text-2xl font-semibold">Your account</h1>
      {error && <p role="alert" className="mt-4 text-sm text-red-900">{error}</p>}
      {!account ? (
        <div className="mt-6">
          <p role="status">{error ? "Account unavailable." : "Loading your account…"}</p>
          {error && <button onClick={() => void refresh()} className="mt-4 font-medium underline">Try again</button>}
        </div>
      ) : staff ? (
        <>
          <dl className="mt-6 space-y-5">
            <div><dt className="text-sm text-stone-600">Name</dt><dd className="mt-1 break-words font-medium">{account.full_name}</dd></div>
            <div><dt className="text-sm text-stone-600">Email address</dt><dd className="mt-1 break-all">{account.email}</dd></div>
          </dl>
          <Link href="/account/security" className="mt-5 block text-sm text-emerald-900 underline">Account security</Link>
          <Link href="/account/privacy" className="mt-4 block text-sm text-emerald-900 underline">Your data and privacy</Link>
          <SignOut busy={busy} signOut={signOut} />
        </>
      ) : (
        <>
          {/* Decision 207: one phone screen; repeats of the bottom menu removed, rare items under More. */}
          <section aria-label="Profile" className="mt-3 rounded-xl bg-gradient-to-br from-emerald-900 to-teal-700 px-4 py-3 text-white">
            <p className="break-words font-semibold">{account.full_name}</p>
            <p className="break-all text-sm text-emerald-50">{account.email}</p>
            <p className="mt-2 flex flex-wrap items-center gap-1.5 text-xs font-medium">
              <span className={`rounded-full px-2 py-0.5 ${account.email_verified ? "bg-emerald-100 text-emerald-950" : "bg-amber-200 text-amber-950"}`}>Email {account.email_verified ? "verified" : "unverified"}</span>
              <span className="sr-only"> · </span>
              <span className={`rounded-full px-2 py-0.5 ${account.phone_verified ? "bg-emerald-100 text-emerald-950" : "bg-amber-200 text-amber-950"}`}>Phone {account.phone_verified ? "verified" : "unverified"}</span>
            </p>
          </section>
          {(!account.email_verified || !account.phone_verified) && <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-sm">
            {!account.email_verified && <Link href="/verify-email" className="font-medium text-amber-900 underline">Verify your email</Link>}
            {!account.phone_verified && <Link href="/verify-phone" className="font-medium text-amber-900 underline">Verify your phone</Link>}
          </div>}
          <nav aria-label="Quick actions" className="mt-3 grid grid-cols-2 gap-2">
            <Link href={landlord ? "/landlord/properties" : "/account/landlord"} className={`${TILE} border-orange-200 bg-orange-50`}><Badge colour="bg-orange-600" path={HOUSE} /><span>{landlord ? "My houses" : "List a house for rent"}</span></Link>
            <Link href="/account/enquiries" className={`${TILE} border-sky-200 bg-sky-50`}><Badge colour="bg-sky-600" path={CHAT} /><span>Enquiries</span></Link>
            <Link href="/account/viewings" className={`${TILE} border-violet-200 bg-violet-50`}><Badge colour="bg-violet-600" path={CALENDAR} /><span>Viewings</span></Link>
            <NoticeLink className={`${TILE} border-rose-200 bg-rose-50`}><Badge colour="bg-rose-600" path={BELL} /></NoticeLink>
          </nav>
          {SHOW_SHORT_STAYS && <StayQuestion />}
          <details data-more className="group mt-3 rounded-xl border border-stone-200 bg-white">
            <summary className="flex cursor-pointer list-none items-center justify-between px-4 py-2.5 text-sm font-medium focus-visible:outline-2 focus-visible:outline-offset-2">
              More
              <span aria-hidden="true" className="text-stone-500 transition group-open:rotate-180">▾</span>
            </summary>
            <ul className="space-y-3 border-t border-stone-200 px-4 py-3 text-sm">
              <li><Link href="/account/security" className="text-emerald-900 underline">Account security</Link></li>
              <li><Link href="/account/reports" className="text-emerald-900 underline">Your reports</Link></li>
              <li><Link href="/account/privacy" className="text-emerald-900 underline">Your data and privacy</Link></li>
              <li><button onClick={() => void signOut(true)} disabled={busy} className="text-emerald-900 underline disabled:opacity-60">Sign out everywhere</button></li>
              <li><Link href="/account/closure" className="text-red-900 underline">Request account closure</Link></li>
            </ul>
          </details>
          <SignOut busy={busy} signOut={signOut} everywhere={false} />
        </>
      )}
    </>
  );
}

const TILE = "flex min-h-14 items-center gap-2 rounded-xl border px-2.5 py-2 text-sm font-semibold leading-tight text-stone-900 focus-visible:outline-2 focus-visible:outline-offset-2";
const HOUSE = "M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z";
const CHAT = "M4 5h16v11H8l-4 4z";
const CALENDAR = "M4 6h16v14H4zM4 10h16M8 3v4m8-4v4";
const BELL = "M6 16V11a6 6 0 0 1 12 0v5l2 2H4zm4 4h4";

function Badge({ colour, path }: { colour: string; path: string }) {
  return (
    <span className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-white ${colour}`}>
      <svg viewBox="0 0 24 24" aria-hidden="true" focusable="false" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round"><path d={path} /></svg>
    </span>
  );
}

function SignOut({ busy, signOut, everywhere = true }: { busy: boolean; signOut: (all: boolean) => Promise<void>; everywhere?: boolean }) {
  return (
    <div className="mt-3 flex flex-wrap gap-3" aria-busy={busy}>
      <button onClick={() => void signOut(false)} disabled={busy} className="rounded-lg bg-emerald-900 px-5 py-2.5 text-sm font-medium text-white focus-visible:outline-2 focus-visible:outline-offset-4 disabled:opacity-60">{busy ? "Please wait…" : "Sign out"}</button>
      {everywhere && <button onClick={() => void signOut(true)} disabled={busy} className="rounded-lg border border-stone-300 px-4 py-2.5 text-sm focus-visible:outline-2 focus-visible:outline-offset-4 disabled:opacity-60">Sign out everywhere</button>}
    </div>
  );
}
