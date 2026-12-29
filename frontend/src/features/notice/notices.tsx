"use client";

import Link from "next/link";
import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { accountMutation } from "@/lib/auth-api";

type Notice = { id: string; kind: string; text: string; link: string; created_at: string; read: boolean };
type NoticeList = { items: Notice[]; unread: number };
type Settings = { email: boolean; sms: boolean; email_available: boolean; sms_available: boolean; version: number };
type Delivery = { id: string; kind: string; channel: "email" | "sms"; state: string; attempts: number; manual_retries: number; last_error: string | null; account_name: string; created_at: string; updated_at: string; next_attempt_at: string; can_retry: boolean };
type DeliveryList = { items: Delivery[]; failed: number; pending: number };

const KINDS: Record<string, string> = {
  enquiry_message: "New message", viewing_requested: "Viewing request", viewing_updated: "Viewing update",
  viewing_reminder: "Viewing reminder", report_closed: "Report update", listing_suspended: "Listing paused",
  house_alert: "New house for your alert", enquiry_waiting: "A renter is waiting",
  saved_gone: "Saved house gone", saved_new_rent: "Saved house rent changed",
};
const ERRORS: Record<string, string> = {
  account_inactive: "The account is no longer active", channel_disabled: "The person switched this channel off",
  recipient_missing: "No confirmed address or number", recipient_unsupported: "The address or number cannot receive messages",
  sink_failed: "Sending kept failing",
};
const button = "rounded-lg border border-stone-300 px-4 py-2 text-sm disabled:opacity-60";

function when(value: string) {
  return new Date(value).toLocaleString("en-NG", { timeZone: "Africa/Lagos", day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
}

async function read<T>(url: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(url, { credentials: "same-origin", cache: "no-store", signal });
  if (response.status === 401) throw new Error("Sign in to see your notifications.");
  if (response.status === 403) throw new Error("You do not have access to this page.");
  if (!response.ok) throw new Error("Notifications are unavailable right now. Please try again shortly.");
  return response.json() as Promise<T>;
}

function message(failure: unknown) {
  return failure instanceof Error ? failure.message : "Please try again shortly.";
}

/** A link with the unread count, for signed-in account pages only. */
export function NoticeLink({ className = "mt-4 block text-sm text-emerald-900 underline", children }: { className?: string; children?: ReactNode }) {
  const [unread, setUnread] = useState<number | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    read<NoticeList>("/api/v1/auth/notices", controller.signal).then(view => setUnread(view.unread)).catch(() => undefined);
    return () => controller.abort();
  }, []);
  return <Link href="/account/notifications" className={className}>{children}<span>Notifications{unread ? ` (${unread} new)` : ""}</span></Link>;
}

function SettingsForm() {
  const [settings, setSettings] = useState<Settings | null>(null);
  const [email, setEmail] = useState(true);
  const [sms, setSms] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [saved, setSaved] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    read<Settings>("/api/v1/auth/notice-settings", controller.signal).then(view => { setSettings(view); setEmail(view.email); setSms(view.sms); }).catch(() => undefined);
    return () => controller.abort();
  }, []);
  async function save(event: FormEvent) {
    event.preventDefault();
    if (!settings) return;
    setBusy(true); setProblem(""); setSaved(false);
    try {
      const view = await accountMutation<Settings>("notice-settings", { email, sms, expected_version: settings.version });
      setSettings(view); setEmail(view.email); setSms(view.sms); setSaved(true);
    } catch (failure) { setProblem(message(failure)); }
    finally { setBusy(false); }
  }
  if (!settings) return null;
  return (
    <form onSubmit={save} aria-labelledby="notice-settings-heading" className="mt-8 space-y-3 rounded-xl border border-stone-200 p-4 text-sm">
      <h2 id="notice-settings-heading" className="font-semibold">How we tell you</h2>
      <p className="text-stone-600">You always see notifications here. Messages never include names, message text, phone numbers or addresses; open the app to read them.</p>
      <label className="flex items-start gap-2"><input type="checkbox" checked={email} onChange={event => { setEmail(event.target.checked); setSaved(false); }} disabled={!settings.email_available} className="mt-1" /><span>Email me{!settings.email_available && " (confirm your email address first)"}</span></label>
      <label className="flex items-start gap-2"><input type="checkbox" checked={sms} onChange={event => { setSms(event.target.checked); setSaved(false); }} disabled={!settings.sms_available} className="mt-1" /><span>Text me{!settings.sms_available && <> (<Link href="/verify-phone" className="text-emerald-900 underline">confirm your phone number</Link> first)</>}</span></label>
      <p className="text-stone-600">If a listing of yours is paused for review, we always email you, even with email switched off.</p>
      <button type="submit" disabled={busy} className="rounded-lg bg-emerald-900 px-4 py-2 font-semibold text-white disabled:opacity-60">Save</button>
      {saved && <p role="status" className="text-emerald-900">Saved.</p>}
      {problem && <p role="alert" className="text-red-900">{problem}</p>}
    </form>
  );
}

export function NoticesPage() {
  const [view, setView] = useState<NoticeList | null>(null);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    read<NoticeList>("/api/v1/auth/notices", controller.signal).then(setView).catch((failure: Error) => { if (!controller.signal.aborted) setProblem(failure.message); });
    return () => controller.abort();
  }, []);
  async function markRead() {
    const newest = view?.items[0];
    if (!newest) return;
    setBusy(true); setProblem("");
    try { setView(await accountMutation<NoticeList>("notices/read", { up_to: newest.id })); }
    catch (failure) { setProblem(message(failure)); }
    finally { setBusy(false); }
  }
  return (
    <>
      <h1 className="text-2xl font-semibold tracking-tight">Notifications</h1>
      {problem && <p role="alert" className="mt-4 text-sm text-red-900">{problem}</p>}
      {view && view.items.length === 0 && <p className="mt-6 text-sm text-stone-600">You have no notifications yet.</p>}
      {view && view.unread > 0 && <button type="button" onClick={markRead} disabled={busy} className={`mt-4 ${button}`}>Mark all as read</button>}
      <ul className="mt-4 space-y-2">{view?.items.map(item => (
        <li key={item.id}>
          <Link href={item.link} className={`block rounded-xl border p-3 text-sm ${item.read ? "border-stone-200" : "border-emerald-900 bg-emerald-50"}`}>
            <span className="font-medium">{KINDS[item.kind] ?? "Update"}{!item.read && <span className="sr-only"> (new)</span>}</span>
            <span className="mt-1 block">{item.text}</span>
            <span className="mt-1 flex items-center justify-between gap-2 text-xs text-stone-600">{when(item.created_at)}<span aria-hidden="true" className="text-sm font-semibold text-emerald-900">Open ›</span></span>
          </Link>
        </li>
      ))}</ul>
      <SettingsForm />
      <Link href="/account" className="mt-6 inline-block text-sm text-emerald-900 underline">Back to your account</Link>
    </>
  );
}

export function DeliveriesPage() {
  const [failedOnly, setFailedOnly] = useState(true);
  const [view, setView] = useState<DeliveryList | null>(null);
  const [problem, setProblem] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    read<DeliveryList>(`/api/v1/auth/notice-deliveries?failed=${failedOnly}`, controller.signal).then(setView).catch((failure: Error) => { if (!controller.signal.aborted) setProblem(failure.message); });
    return () => controller.abort();
  }, [failedOnly]);
  async function retry(item: Delivery) {
    setBusy(true); setProblem(""); setNotice("");
    try {
      setView(await accountMutation<DeliveryList>(`notice-deliveries/${item.id}/retry`, { expected_manual_retries: item.manual_retries }));
      setFailedOnly(true); setNotice("Queued for another round of attempts.");
    } catch (failure) { setProblem(message(failure)); }
    finally { setBusy(false); }
  }
  return (
    <div aria-busy={busy}>
      <h1 className="text-2xl font-semibold tracking-tight">Notice deliveries</h1>
      <p className="mt-2 text-sm text-stone-600">Email and text deliveries, without their contents or contact details. Only local test sinks are connected; no real messages are sent.</p>
      {view && <p className="mt-3 text-sm">{view.failed} failed · {view.pending} waiting</p>}
      <div className="mt-3 flex gap-2">
        <button type="button" onClick={() => setFailedOnly(true)} aria-pressed={failedOnly} className={button}>Failed only</button>
        <button type="button" onClick={() => setFailedOnly(false)} aria-pressed={!failedOnly} className={button}>All recent</button>
      </div>
      {problem && <p role="alert" className="mt-4 text-sm text-red-900">{problem}</p>}
      {notice && <p role="status" className="mt-4 rounded-lg bg-emerald-50 p-3 text-sm text-emerald-950">{notice}</p>}
      {view?.items.length === 0 && <p className="mt-6 text-sm text-stone-600">{failedOnly ? "No failed deliveries." : "No deliveries yet."}</p>}
      {view?.items.map(item => (
        <article key={item.id} className="mt-4 rounded-lg border border-stone-200 p-4 text-sm">
          <p className="font-medium">{KINDS[item.kind] ?? item.kind} · {item.channel === "sms" ? "Text" : "Email"} · {item.state}</p>
          <p className="mt-1 text-stone-600">To {item.account_name} · attempts {item.attempts} · manual retries {item.manual_retries} · created {when(item.created_at)} · updated {when(item.updated_at)}</p>
          {item.last_error && <p className="mt-1">{ERRORS[item.last_error] ?? item.last_error}</p>}
          {item.can_retry && <button type="button" onClick={() => retry(item)} disabled={busy} className={`mt-3 ${button}`}>Try again</button>}
        </article>
      ))}
      <Link href="/account/security" className="mt-6 inline-block text-sm text-emerald-900 underline">Back to account security</Link>
    </div>
  );
}
