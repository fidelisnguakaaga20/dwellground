"use client";

import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";
import { accountMutation } from "@/lib/auth-api";

type Role = "administrator" | "property_verifier" | "field_reporter";
type Account = {
  id: string; full_name: string; email: string; role: Role; status: "active" | "suspended" | "closed";
  setup: "complete" | "invited" | "expired"; invite_expires_at: string | null; last_sign_in_at: string | null;
  open_work: { verification: number; area: number; reports: number }; version: number;
};
type StaffEvent = { action: string; reason: string; previous_role: string | null; role: string; actor_name: string; version: number; created_at: string };
type Action = "resend_invite" | "change_role" | "suspend" | "reactivate" | "reset_mfa";

const ROLES: Record<Role, string> = { administrator: "Administrator", property_verifier: "Property verifier", field_reporter: "Field reporter" };
const REASONS: Record<string, string> = {
  new_staff: "New staff member", role_change: "Change of duties", lost_device: "Lost or replaced phone",
  security_review: "Security concern", policy_review: "Policy concern", left_team: "Left the team",
};
const ACTIONS: Record<string, string> = {
  invited: "Invited", invite_resent: "Invitation resent", role_changed: "Role changed", suspended: "Suspended",
  reactivated: "Reactivated", mfa_reset: "Authenticator reset",
};
const SETUP: Record<Account["setup"], string> = { complete: "Set up", invited: "Invitation sent", expired: "Invitation expired" };
const field = "mt-1 w-full rounded-lg border border-stone-300 px-3 py-2 text-base";
const button = "rounded-lg border border-stone-300 px-3 py-2 text-sm disabled:opacity-60";

function when(value: string) {
  return new Date(value).toLocaleString("en-NG", { timeZone: "Africa/Lagos", day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
}

class SignedOut extends Error {}

async function read<T>(url: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(url, { credentials: "same-origin", cache: "no-store", signal });
  if (response.status === 401) throw new SignedOut("Sign in with your authenticator to manage staff.");
  if (response.status === 403) throw new Error("Only the privileged administrator can manage staff.");
  if (!response.ok) throw new Error("Staff accounts are unavailable right now. Please try again shortly.");
  return response.json() as Promise<T>;
}

function problemText(failure: unknown) {
  return failure instanceof Error ? failure.message : "Please try again shortly.";
}

function InviteForm({ onDone }: { onDone: (account: Account) => void }) {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [requestId, setRequestId] = useState(() => crypto.randomUUID());
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    setBusy(true); setProblem("");
    try {
      const account = await accountMutation<Account>("staff", {
        full_name: String(data.get("full_name") ?? ""), email: String(data.get("email") ?? ""),
        role: String(data.get("role") ?? "administrator"), request_id: requestId,
      });
      form.reset(); setRequestId(crypto.randomUUID()); onDone(account);
    } catch (failure) { setProblem(problemText(failure)); }
    finally { setBusy(false); }
  }
  return (
    <form onSubmit={submit} aria-labelledby="invite-heading" className="mt-6 space-y-3 rounded-xl border border-stone-200 p-4 text-sm">
      <h2 id="invite-heading" className="font-semibold">Invite a staff member</h2>
      <p className="text-stone-600">They get an email with a link to choose their password and set up an authenticator app. The link works once, for 24 hours. This local version only sends to example.com, example.net or example.org addresses, into the project&apos;s test mail folder.</p>
      <label className="block">Full name<input name="full_name" required minLength={2} maxLength={100} autoComplete="off" className={field} /></label>
      <label className="block">Work email<input name="email" type="email" required maxLength={254} autoComplete="off" className={field} /></label>
      <label className="block">Role<select name="role" defaultValue="administrator" className={field}>{Object.entries(ROLES).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
      <button type="submit" disabled={busy} className="rounded-lg bg-emerald-900 px-4 py-2 font-semibold text-white disabled:opacity-60">{busy ? "Sending…" : "Send invitation"}</button>
      {problem && <p role="alert" className="text-red-900">{problem}</p>}
    </form>
  );
}

function History({ id }: { id: string }) {
  const [items, setItems] = useState<StaffEvent[] | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    read<{ items: StaffEvent[] }>(`/api/v1/auth/staff/${id}/events`, controller.signal).then(view => setItems(view.items)).catch(() => { if (!controller.signal.aborted) setItems([]); });
    return () => controller.abort();
  }, [id]);
  if (!items) return <p className="mt-2 text-stone-600">Loading history…</p>;
  if (items.length === 0) return <p className="mt-2 text-stone-600">No changes made here yet.</p>;
  return (
    <ol className="mt-2 space-y-1 text-stone-700">{items.map(item => (
      <li key={item.version}>{when(item.created_at)} · {ACTIONS[item.action] ?? item.action}{item.previous_role ? ` from ${ROLES[item.previous_role as Role]} to ${ROLES[item.role as Role]}` : ""} · {REASONS[item.reason] ?? item.reason} · by {item.actor_name}</li>
    ))}</ol>
  );
}

function StaffCard({ account, onChange }: { account: Account; onChange: (account: Account, message: string) => void }) {
  const [reason, setReason] = useState("security_review");
  const [role, setRole] = useState<Role>(account.role);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [showHistory, setShowHistory] = useState(false);
  const work = account.open_work.verification + account.open_work.area + account.open_work.reports;
  const active = account.status === "active";
  async function run(action: Action, done: string, question?: string) {
    if (question && !window.confirm(question)) return;
    setBusy(true); setProblem("");
    try {
      const view = await accountMutation<Account>(`staff/${account.id}/change`, {
        action, reason: action === "change_role" && reason === "security_review" ? "role_change" : reason,
        expected_version: account.version, request_id: crypto.randomUUID(), ...(action === "change_role" ? { role } : {}),
      });
      onChange(view, done);
    } catch (failure) { setProblem(problemText(failure)); }
    finally { setBusy(false); }
  }
  return (
    <article className="mt-4 rounded-xl border border-stone-200 p-4 text-sm" aria-busy={busy} aria-label={account.full_name}>
      <h3 className="font-semibold">{account.full_name}</h3>
      <p className="mt-1 break-all text-stone-600">{account.email}</p>
      <p className="mt-1">{ROLES[account.role]} · {active ? "Active" : account.status === "suspended" ? "Suspended" : "Closed"} · {SETUP[account.setup]}{account.invite_expires_at ? ` until ${when(account.invite_expires_at)}` : ""}</p>
      <p className="mt-1 text-stone-600">{account.last_sign_in_at ? `Last signed in ${when(account.last_sign_in_at)}` : "Has not signed in yet"} · {work === 0 ? "No open work" : `Open work: ${account.open_work.verification} verification, ${account.open_work.area} area, ${account.open_work.reports} reports`}</p>
      {account.status !== "closed" && (
        <div className="mt-3 space-y-3">
          <label className="block">Reason for a change<select value={reason} onChange={event => setReason(event.target.value)} className={field}>{Object.entries(REASONS).filter(([value]) => value !== "new_staff").map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
          <div className="flex flex-wrap gap-2">
            {active
              ? <button type="button" disabled={busy} onClick={() => run("suspend", `${account.full_name} is suspended and signed out everywhere.`, `Suspend ${account.full_name}? They are signed out at once.`)} className={button}>Suspend</button>
              : <button type="button" disabled={busy} onClick={() => run("reactivate", `${account.full_name} can sign in again.`)} className={button}>Reactivate</button>}
            {active && account.setup === "complete" && <button type="button" disabled={busy} onClick={() => run("reset_mfa", `Authenticator reset. ${account.full_name} has been emailed a new setup link.`, `Reset ${account.full_name}'s authenticator? Their backup codes stop working and they are signed out.`)} className={button}>Reset authenticator</button>}
            {active && account.setup !== "complete" && <button type="button" disabled={busy} onClick={() => run("resend_invite", "A new link was emailed. The old link no longer works.")} className={button}>Resend invitation</button>}
          </div>
          <div className="flex flex-wrap items-end gap-2">
            <label className="block grow">New role<select value={role} onChange={event => setRole(event.target.value as Role)} className={field}>{Object.entries(ROLES).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
            <button type="button" disabled={busy || role === account.role || work > 0} onClick={() => run("change_role", `${account.full_name} is now ${ROLES[role]}.`)} className={button}>Change role</button>
          </div>
          {work > 0 && <p className="text-stone-600">Reassign or finish their open work before changing the role.</p>}
        </div>
      )}
      {problem && <p role="alert" className="mt-2 text-red-900">{problem}</p>}
      <button type="button" onClick={() => setShowHistory(value => !value)} aria-expanded={showHistory} className="mt-3 text-emerald-900 underline">{showHistory ? "Hide history" : "Show history"}</button>
      {showHistory && <History id={account.id} />}
    </article>
  );
}

export function StaffPage() {
  const [items, setItems] = useState<Account[] | null>(null);
  const [problem, setProblem] = useState("");
  const [notice, setNotice] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    // Reload on return to the tab so a sign-out elsewhere ends this view; hide names on leaving.
    const refresh = () => {
      if (document.hidden) return;
      read<{ items: Account[] }>("/api/v1/auth/staff", controller.signal)
        .then(view => { setItems(view.items); setProblem(""); })
        .catch((failure: Error) => {
          if (controller.signal.aborted) return;
          if (failure instanceof SignedOut) { setItems(null); window.location.replace("/login"); return; }
          setProblem(failure.message);
        });
    };
    const clear = () => { setItems(null); setNotice(""); };
    refresh(); window.addEventListener("focus", refresh); window.addEventListener("pagehide", clear);
    return () => { controller.abort(); window.removeEventListener("focus", refresh); window.removeEventListener("pagehide", clear); };
  }, []);
  function replace(account: Account, message: string) {
    setItems(current => [...(current ?? []).filter(item => item.id !== account.id), account].sort((a, b) => a.full_name.localeCompare(b.full_name)));
    setNotice(message);
  }
  return (
    <>
      <h1 className="text-2xl font-semibold tracking-tight">Staff accounts</h1>
      <p className="mt-2 text-sm text-stone-600">Administrators, property verifiers and field reporters. Privileged administrator and founder accounts are managed outside the app. You cannot change your own account here.</p>
      {problem && <p role="alert" className="mt-4 text-sm text-red-900">{problem}</p>}
      {notice && <p role="status" className="mt-4 rounded-lg bg-emerald-50 p-3 text-sm text-emerald-950">{notice}</p>}
      <InviteForm onDone={account => replace(account, `Invitation emailed to ${account.email}.`)} />
      <h2 className="mt-8 font-semibold">Current staff</h2>
      {items && items.length === 0 && <p className="mt-2 text-sm text-stone-600">No staff accounts yet.</p>}
      {items?.map(account => <StaffCard key={`${account.id}-${account.version}`} account={account} onChange={replace} />)}
      <Link href="/account/security" className="mt-6 inline-block text-sm text-emerald-900 underline">Back to account security</Link>
    </>
  );
}
