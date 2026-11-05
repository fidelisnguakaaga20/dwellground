"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { accountMutation } from "@/lib/auth-api";
import { OutcomePanel, ReportForm } from "@/features/moderation/reports";

type Summary = { id: string; property_id: string; listing_label: string | null; counterpart: string; role: "tenant" | "owner"; state: "open" | "closed"; version: number; message_count: number; unread: number; updated_at: string };
type Message = { sequence: number; author: "tenant" | "owner"; body: string; created_at: string };
type Detail = Summary & { messages: Message[] };
type Reveal = { property_id: string; listing_label: string | null; tenant: string; channel: "phone" | "whatsapp"; created_at: string };

function when(value: string) { return new Date(value).toLocaleString("en-NG", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }); }

async function read<T>(url: string, signal: AbortSignal): Promise<T> {
  const response = await fetch(url, { credentials: "same-origin", cache: "no-store", signal });
  if (response.status === 401) throw new Error("Sign in to see your enquiries.");
  if (response.status === 404) throw new Error("This enquiry is not available.");
  if (!response.ok) throw new Error("Enquiries are unavailable right now. Please try again shortly.");
  return response.json() as Promise<T>;
}

function title(item: Summary) {
  return item.role === "tenant" ? "Your question to the owner" : `${item.counterpart} asked about ${item.listing_label ?? "your rental"}`;
}

export function EnquiryList() {
  const [items, setItems] = useState<Summary[] | null>(null);
  const [reveals, setReveals] = useState<Reveal[]>([]);
  const [problem, setProblem] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    read<{ items: Summary[] }>("/api/v1/auth/enquiries", controller.signal).then(view => setItems(view.items)).catch((failure: Error) => { if (!controller.signal.aborted) setProblem(failure.message); });
    read<{ items: Reveal[] }>("/api/v1/auth/contact-reveals", controller.signal).then(view => setReveals(view.items)).catch(() => undefined);
    return () => controller.abort();
  }, []);
  return (
    <>
      <h1 className="text-2xl font-semibold tracking-tight">Enquiries</h1>
      <p className="mt-3 text-sm leading-relaxed text-stone-600">Questions between tenants and owners. Only the two people in an enquiry can read it. Notices appear here only; no email or text message is sent.</p>
      {problem && <p role="alert" className="mt-6 text-sm text-red-900">{problem}</p>}
      {!problem && items === null && <p role="status" className="mt-6">Loading enquiries…</p>}
      {items?.length === 0 && <p role="status" className="mt-6 rounded-lg bg-stone-50 p-4 text-sm text-stone-600">You have no enquiries yet. <Link href="/listings" className="text-emerald-900 underline underline-offset-4">Browse rentals</Link></p>}
      <ul className="mt-6 space-y-3">
        {items?.map(item => (
          <li key={item.id}>
            <Link href={`/account/enquiries/${item.id}`} className="block rounded-xl border border-stone-200 p-4 text-sm focus-visible:outline-2 focus-visible:outline-offset-4">
              <span className="font-semibold text-emerald-900">{title(item)}</span>
              <span className="mt-1 block text-stone-600">{item.state === "open" ? "Open" : "Closed"} · {item.message_count} message{item.message_count === 1 ? "" : "s"} · {when(item.updated_at)}{item.unread > 0 && <strong className="ml-2 rounded bg-amber-100 px-1.5 py-0.5 text-amber-950">{item.unread} new</strong>}</span>
            </Link>
          </li>
        ))}
      </ul>
      {reveals.length > 0 && <section aria-labelledby="reveals-heading" className="mt-8 text-sm">
        <h2 id="reveals-heading" className="text-lg font-semibold">Who viewed your number</h2>
        <ul className="mt-3 space-y-1">{reveals.map((item, index) => <li key={index}>{item.tenant} viewed your {item.channel === "whatsapp" ? "WhatsApp" : "phone"} number for {item.listing_label ?? "your rental"} · {when(item.created_at)}</li>)}</ul>
        <p className="mt-3 text-stone-600">To stop future views, change your sharing choices on the listing. Numbers already seen cannot be taken back.</p>
      </section>}
    </>
  );
}

export function EnquiryThread({ enquiryId }: { enquiryId: string }) {
  const [item, setItem] = useState<Detail | null>(null);
  const [problem, setProblem] = useState("");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const reference = useRef("");
  const show = useCallback(async (next: Detail) => {
    setItem(next);
    // Mark everything shown as read; a failure here only leaves the "new" marker.
    if (next.unread > 0) setItem(await accountMutation<Detail>(`enquiries/${next.id}/read`, { seen: next.message_count }).catch(() => next));
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    read<Detail>(`/api/v1/auth/enquiries/${encodeURIComponent(enquiryId)}`, controller.signal).then(show).catch((failure: Error) => { if (!controller.signal.aborted) setProblem(failure.message); });
    return () => controller.abort();
  }, [enquiryId, show]);
  async function send(event: FormEvent) {
    event.preventDefault();
    if (!item) return;
    setBusy(true); setProblem("");
    reference.current ||= crypto.randomUUID();
    try {
      await show(await accountMutation<Detail>(`enquiries/${item.id}/messages`, { request_id: reference.current, expected_message_count: item.message_count, body: text }));
      setText(""); reference.current = "";
    } catch (failure) {
      setProblem(failure instanceof Error ? failure.message : "Please try again shortly.");
    } finally { setBusy(false); }
  }
  async function close() {
    if (!item) return;
    setBusy(true); setProblem("");
    try { await show(await accountMutation<Detail>(`enquiries/${item.id}/close`, { expected_version: item.version })); }
    catch (failure) { setProblem(failure instanceof Error ? failure.message : "Please try again shortly."); }
    finally { setBusy(false); }
  }
  async function reload() {
    setProblem("");
    try { await show(await read<Detail>(`/api/v1/auth/enquiries/${encodeURIComponent(enquiryId)}`, new AbortController().signal)); }
    catch (failure) { setProblem(failure instanceof Error ? failure.message : "Please try again shortly."); }
  }
  return (
    <>
      <Link href="/account/enquiries" className="text-sm text-emerald-900 underline underline-offset-4">All enquiries</Link>
      {!problem && !item && <p role="status" className="mt-6">Loading enquiry…</p>}
      {item && <>
        <h1 className="mt-4 text-2xl font-semibold tracking-tight">{title(item)}</h1>
        <p className="mt-2 text-sm text-stone-600">{item.state === "open" ? "Open" : "Closed"}{item.role === "tenant" && <> · <Link href={`/listings/${item.property_id}`} className="text-emerald-900 underline underline-offset-4">View rental</Link></>}</p>
        <ol className="mt-6 space-y-3" aria-label="Messages">
          {item.messages.map(message => (
            <li key={message.sequence} className={`rounded-xl p-3 text-sm ${message.author === item.role ? "ml-8 bg-emerald-50" : "mr-8 bg-stone-100"}`}>
              <p className="font-medium">{message.author === item.role ? "You" : item.counterpart}</p>
              <p className="mt-1 whitespace-pre-wrap">{message.body}</p>
              <p className="mt-1 text-xs text-stone-600">{when(message.created_at)}</p>
            </li>
          ))}
        </ol>
        {item.state === "open" ? <>
          <form onSubmit={send} className="mt-6 space-y-2">
            <label htmlFor="enquiry-reply" className="block text-sm font-medium">Reply</label>
            <textarea id="enquiry-reply" value={text} onChange={event => { setText(event.target.value); reference.current = ""; }} maxLength={1000} rows={3} required className="block w-full rounded-lg border border-stone-300 px-3 py-2 text-sm" />
            <p className="text-sm text-stone-600">Do not include phone numbers, emails or links.</p>
            <div className="flex flex-wrap gap-3">
              <button type="submit" disabled={busy || text.trim().length < 2} className="rounded-lg bg-emerald-900 px-4 py-2 text-sm font-semibold text-white disabled:opacity-60">Send reply</button>
              <button type="button" onClick={reload} disabled={busy} className="rounded-lg border border-stone-300 px-4 py-2 text-sm">Check for new messages</button>
              <button type="button" onClick={close} disabled={busy} className="rounded-lg border border-stone-300 px-4 py-2 text-sm">Close enquiry</button>
            </div>
          </form>
        </> : <p role="status" className="mt-6 rounded-lg bg-stone-50 p-4 text-sm text-stone-600">This enquiry is closed. {item.role === "tenant" ? "You can start a new one from the rental page." : ""}</p>}
        <OutcomePanel context="enquiry" contextId={item.id} />
        <ReportForm subject="enquiry" subjectId={item.id} prompt={item.role === "tenant" ? "Report a problem with this owner" : `Report a problem with ${item.counterpart}`} />
      </>}
      {problem && <p role="alert" className="mt-6 text-sm text-red-900">{problem}</p>}
    </>
  );
}
