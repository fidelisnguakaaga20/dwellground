"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";

import { AccountError, accountMutation } from "@/lib/auth-api";

type ManagedAccount = { id: string; full_name: string; email: string; status: "active" | "suspended" | "closed"; version: number; closure_requested_at: string | null };
type AccountPage = { items: ManagedAccount[]; page: number; page_size: number; has_more: boolean };
type EventPage = { items: { id: string; action: string; reason: string; version: number; created_at: string }[]; page: number; page_size: number; has_more: boolean };

async function readAccounts(page: number): Promise<AccountPage> {
  const response = await fetch(`/api/v1/auth/admin/accounts?page=${page}&page_size=20`, { cache: "no-store", credentials: "same-origin" });
  if (response.status === 401) throw new AccountError(401, "Sign in to continue.");
  if (response.status === 403) throw new AccountError(403, "Administrator permission and a valid staff MFA session are required.");
  if (!response.ok) throw new Error("Unable to load accounts. Please try again.");
  return response.json() as Promise<AccountPage>;
}

export function ManagedAccountsView() {
  const [accounts, setAccounts] = useState<AccountPage | null>(null);
  const [history, setHistory] = useState<{ userId: string; data: EventPage } | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(true);
  const [reason, setReason] = useState("security_review");
  const sequence = useRef(0);

  const load = useCallback(async (page: number) => {
    const current = ++sequence.current;
    try {
      const data = await readAccounts(page);
      if (current !== sequence.current) return;
      setAccounts(null);
      setHistory(null);
      setError("");
      if (current === sequence.current) setAccounts(data);
    } catch (failure) { if (current === sequence.current) { setAccounts(null); setHistory(null); if (failure instanceof AccountError && failure.status === 401) window.location.replace("/login"); setError(failure instanceof Error ? failure.message : "Account access is unavailable."); } }
    finally { if (current === sequence.current) setBusy(false); }
  }, []);

  const invalidate = useCallback(() => { sequence.current++; }, []);

  useEffect(() => {
    const initial = ++sequence.current;
    void readAccounts(1).then((data) => {
      if (initial === sequence.current) { setAccounts(data); setError(""); }
    }).catch((failure: unknown) => {
      if (initial !== sequence.current) return;
      if (failure instanceof AccountError && failure.status === 401) window.location.replace("/login");
      setError(failure instanceof Error ? failure.message : "Account access is unavailable.");
    }).finally(() => { if (initial === sequence.current) setBusy(false); });
    const refresh = () => { setAccounts(null); setHistory(null); setBusy(true); void load(1); };
    const hide = () => { invalidate(); setAccounts(null); setHistory(null); };
    window.addEventListener("focus", refresh);
    window.addEventListener("pageshow", refresh);
    window.addEventListener("pagehide", hide);
    return () => { invalidate(); window.removeEventListener("focus", refresh); window.removeEventListener("pageshow", refresh); window.removeEventListener("pagehide", hide); };
  }, [load, invalidate]);

  async function change(account: ManagedAccount) {
    setBusy(true);
    setError("");
    try {
      await accountMutation(`admin/accounts/${account.id}/status`, { status: account.status === "active" ? "suspended" : "active", expected_version: account.version, reason });
      await load(accounts?.page ?? 1);
    } catch (failure) {
      setAccounts(null);
      setHistory(null);
      if (failure instanceof AccountError && failure.status === 401) window.location.replace("/login");
      setError(failure instanceof Error ? failure.message : "Unable to change account status. Reload the list.");
    } finally { setBusy(false); }
  }

  async function events(userId: string, page: number) {
    const current = sequence.current;
    setBusy(true);
    setHistory(null);
    setError("");
    try {
      const response = await fetch(`/api/v1/auth/admin/accounts/${userId}/events?page=${page}&page_size=20`, { cache: "no-store", credentials: "same-origin" });
      if (!response.ok) { setAccounts(null); throw new Error("History access is unavailable. Reload to check your session and permissions."); }
      const data = await response.json() as EventPage;
      if (current === sequence.current) setHistory({ userId, data });
    } catch (failure) { if (current === sequence.current) setError(failure instanceof Error ? failure.message : "Unable to load history."); }
    finally { if (current === sequence.current) setBusy(false); }
  }

  return <>
    <h1 className="text-2xl font-semibold">Manage ordinary accounts</h1>
    <p className="mt-4 text-sm leading-relaxed">Suspend or reactivate tenant and landlord accounts. Reactivation requires a fresh login. Staff permissions and privacy-request fulfillment are handled separately.</p>
    {error && <p role="alert" className="mt-4 text-sm text-red-900">{error}</p>}
    <button disabled={busy} onClick={() => void load(1)} className="mt-5 text-sm text-emerald-900 underline disabled:opacity-40">Reload accounts</button>
    {!accounts ? <p role="status" className="mt-5">{busy ? "Loading accounts…" : "Account list unavailable."}</p> : <>
      <label htmlFor="status-reason" className="mt-6 block text-sm font-medium">Reason for status change</label>
      <select id="status-reason" value={reason} onChange={(event) => setReason(event.target.value)} className="mt-2 w-full rounded-lg border border-stone-300 px-3 py-3"><option value="security_review">Security review</option><option value="policy_review">Policy review</option></select>
      {accounts.items.length === 0 && <p className="mt-5 text-sm">No ordinary accounts on this page.</p>}
      <ul className="mt-5 space-y-4" aria-label="Ordinary accounts">{accounts.items.map((account) => <li key={account.id} className="rounded-lg border border-stone-200 p-4">
        <p className="break-words font-medium">{account.full_name}</p><p className="mt-1 break-all text-sm">{account.email}</p><p className="mt-2 text-sm">Status: {account.status} · Version: {account.version}</p>
        {account.closure_requested_at && <p className="mt-2 text-sm">Closure requested. The person can reopen it for 30 days; after that the retention job anonymises it.</p>}
        <div className="mt-4 flex flex-wrap gap-4 text-sm">{account.status !== "closed" && <button disabled={busy} onClick={() => void change(account)} className="rounded-lg border border-stone-300 px-4 py-2 disabled:opacity-40">{account.status === "active" ? "Suspend account" : "Reactivate account"}</button>}<button disabled={busy} onClick={() => void events(account.id, 1)} className="underline disabled:opacity-40">View status history</button></div>
        {history?.userId === account.id && <div className="mt-4 text-sm" aria-label="Account status history">
          {history.data.items.length === 0 ? <p>No status changes recorded.</p> : <ul className="space-y-2">{history.data.items.map((item) => <li key={item.id} className="break-words">{item.action.replaceAll("_", " ")} · {item.reason.replaceAll("_", " ")} · {new Date(item.created_at).toLocaleString()}</li>)}</ul>}
          <div className="mt-3 flex gap-4"><button disabled={busy || history.data.page <= 1} onClick={() => void events(account.id, history.data.page - 1)} className="underline disabled:opacity-40">Previous history</button><button disabled={busy || !history.data.has_more} onClick={() => void events(account.id, history.data.page + 1)} className="underline disabled:opacity-40">Next history</button></div>
        </div>}
      </li>)}</ul>
      <div className="mt-5 flex gap-4 text-sm"><button disabled={busy || accounts.page <= 1} onClick={() => void load(accounts.page - 1)} className="underline disabled:opacity-40">Previous accounts</button><button disabled={busy || !accounts.has_more} onClick={() => void load(accounts.page + 1)} className="underline disabled:opacity-40">Next accounts</button></div>
    </>}
    <Link href="/account/security" className="mt-6 inline-block text-sm text-emerald-900 underline">Back to security</Link>
  </>;
}
