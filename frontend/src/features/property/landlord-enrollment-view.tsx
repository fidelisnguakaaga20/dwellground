"use client";

import { passwordField, PasswordOrGoogle } from "@/features/auth/google";

import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";
import { AccountError, accountMutation, currentAccount, type Account } from "@/lib/auth-api";

export function LandlordEnrollmentView() {
  const [account, setAccount] = useState<Account | null>(null);
  const [password, setPassword] = useState("");
  const [acknowledgement, setAcknowledgement] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const staff = account?.roles.some((role) => !["tenant", "landlord"].includes(role));
  useEffect(() => {
    const controller = new AbortController();
    const load = async () => {
      try { const user = await currentAccount(controller.signal); if (!controller.signal.aborted) setAccount(user); }
      catch (failure) {
        if (controller.signal.aborted) return;
        setAccount(null);
        if (failure instanceof AccountError && failure.status === 401) window.location.replace("/login");
        else setError("Unable to load your account. Reload to try again.");
      }
    };
    void load();
    const hide = () => { setPassword(""); setAcknowledgement(false); setAccount(null); };
    window.addEventListener("pagehide", hide);
    window.addEventListener("pageshow", load);
    return () => { controller.abort(); window.removeEventListener("pagehide", hide); window.removeEventListener("pageshow", load); };
  }, []);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError("");
    try {
      await accountMutation("landlord-enrollment", { ...passwordField(password), acknowledgement });
      window.location.replace("/landlord/properties");
    } catch (failure) {
      if (failure instanceof AccountError && failure.status === 401) window.location.replace("/login");
      setError(failure instanceof Error ? failure.message : "Unable to turn on listing.");
    } finally { setPassword(""); setBusy(false); }
  }

  return <>
    {/* Decision 209: one phone screen, in the orange of "List my house" on the home page. */}
    <header className="rounded-xl bg-gradient-to-br from-orange-800 via-orange-700 to-amber-700 px-4 py-3 text-white">
      <h1 className="text-2xl font-semibold">List a house for rent</h1>
      <p className="mt-1 text-sm leading-snug text-orange-50">Add your houses and list them yourself. Renters see them straight away. No agent, no fee.</p>
    </header>
    {error && <p role="alert" className="mt-4 text-sm text-red-900">{error}</p>}
    {!account ? <p className="mt-6" role="status">{error ? "Account unavailable." : "Loading your account…"}</p> : staff ? <p className="mt-6 text-sm">Staff accounts cannot list houses here.</p> : account.roles.includes("landlord") ? <Link href="/landlord/properties" className="mt-6 inline-block text-emerald-900 underline">Open my houses</Link> : !account.email_verified ? <p className="mt-6 text-sm">Verify your email first. <Link href="/verify-email" className="text-emerald-900 underline">Verify email</Link></p> : <form onSubmit={(event) => void submit(event)} className="mt-4 space-y-4" aria-busy={busy}>
      <PasswordOrGoogle id="landlord-password" goal="landlord" value={password} onChange={setPassword} className="mt-2 w-full rounded-lg border border-stone-300 px-3 py-3" />
      <label className="flex items-start gap-3 rounded-xl border border-amber-200 bg-amber-50 p-3 text-sm leading-snug text-amber-950"><input type="checkbox" required checked={acknowledgement} onChange={(event) => setAcknowledgement(event.target.checked)} className="mt-0.5 size-4 shrink-0 accent-orange-700" />I will only list houses that are mine or that I may rent out. Fake listings are removed and the account is banned.</label>
      <button disabled={busy} className="w-full rounded-lg bg-orange-700 px-5 py-3 text-sm font-semibold text-white shadow-sm hover:bg-orange-800 focus-visible:outline-2 focus-visible:outline-offset-4 disabled:opacity-60">{busy ? "Turning on…" : "Turn on listing"}</button>
      <p className="text-xs text-stone-600">Your other devices will be signed out. You can still rent with this account.</p>
    </form>}
    <Link href="/account" className="mt-4 block text-sm text-emerald-900 underline">Back to account</Link>
  </>;
}
