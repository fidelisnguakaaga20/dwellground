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
  if (!response.ok) throw new Error("Messages are unavailable right now. Please try again shortly.");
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
    // Decision 231: "new" markers refresh by themselves while the list is visible.
    const timer = window.setInterval(() => {
      if (document.visibilityState !== "visible") return;
      read<{ items: Summary[] }>("/api/v1/auth/enquiries", controller.signal).then(view => setItems(view.items)).catch(() => undefined);
    }, 15_000);
    return () => { controller.abort(); window.clearInterval(timer); };
  }, []);
  return (
    <>
      <h1 className="text-2xl font-semibold tracking-tight">Messages</h1>
      <p className="mt-3 text-sm leading-relaxed text-stone-600">Your conversations with renters and owners. Only the two people in a conversation can read it. We also email you when a new message arrives, unless you turn that off under Notifications.</p>
      {problem && <p role="alert" className="mt-6 text-sm text-red-900">{problem}</p>}
      {!problem && items === null && <p role="status" className="mt-6">Loading enquiries…</p>}
      {items?.length === 0 && <p role="status" className="mt-6 rounded-lg bg-stone-50 p-4 text-sm text-stone-600">You have no messages yet. <Link href="/listings" className="text-emerald-900 underline underline-offset-4">Browse rentals</Link></p>}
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

// Decision 231: an open conversation updates by itself, like a chat app. While the page is
// visible it asks every few seconds whether anything changed; a hidden tab asks nothing.
const LIVE_EVERY_MS = 5000;

export function EnquiryThread({ enquiryId }: { enquiryId: string }) {
  const [item, setItem] = useState<Detail | null>(null);
  const [problem, setProblem] = useState("");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [heard, setHeard] = useState("");
  const reference = useRef("");
  const latest = useRef<Detail | null>(null);
  const end = useRef<HTMLDivElement | null>(null);
  const show = useCallback(async (next: Detail) => {
    // A slower answer that started before a newer one must not bring old messages back.
    if (latest.current && next.version < latest.current.version) return;
    const before = latest.current?.message_count ?? 0;
    latest.current = next;
    setItem(next);
    if (before > 0 && next.message_count > before && next.messages.at(-1)?.author !== next.role) setHeard(`New message from ${next.counterpart}.`);
    // Mark everything shown as read; a failure here only leaves the "new" marker.
    if (next.unread > 0) {
      const read = await accountMutation<Detail>(`enquiries/${next.id}/read`, { seen: next.message_count }).catch(() => next);
      if (read.version >= (latest.current?.version ?? 0)) { latest.current = read; setItem(read); }
    }
  }, []);
  const count = item?.message_count ?? 0;
  useEffect(() => { if (count > 0) end.current?.scrollIntoView({ block: "nearest" }); }, [count]);
  useEffect(() => {
    let stopped = false;
    let controller = new AbortController();
    const url = `/api/v1/auth/enquiries/${encodeURIComponent(enquiryId)}`;
    const load = async (first: boolean) => {
      if (!first && (document.visibilityState !== "visible" || latest.current?.state === "closed")) return;
      controller.abort();
      controller = new AbortController();
      try {
        const next = await read<Detail>(url, controller.signal);
        if (stopped || (!first && latest.current && next.version <= latest.current.version)) return;
        await show(next);
      } catch (failure) {
        // A missed live check is retried on the next tick; only the first load reports.
        if (first && !stopped && !controller.signal.aborted) setProblem(failure instanceof Error ? failure.message : "Please try again shortly.");
      }
    };
    void load(true);
    const timer = window.setInterval(() => { void load(false); }, LIVE_EVERY_MS);
    const wake = () => { if (document.visibilityState === "visible") void load(false); };
    document.addEventListener("visibilitychange", wake);
    return () => { stopped = true; controller.abort(); window.clearInterval(timer); document.removeEventListener("visibilitychange", wake); };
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
  return (
    <>
      <Link href="/account/enquiries" className="text-sm text-emerald-900 underline underline-offset-4">All messages</Link>
      {!problem && !item && <p role="status" className="mt-6">Loading enquiry…</p>}
      {item && <>
        <h1 className="mt-4 text-2xl font-semibold tracking-tight">{title(item)}</h1>
        <p className="mt-2 text-sm text-stone-600">{item.state === "open" ? "Open" : "Closed"}{item.role === "tenant" && <> · <Link href={`/listings/${item.property_id}`} className="text-emerald-900 underline underline-offset-4">View rental</Link></>}</p>
        <ol className="mt-6 flex flex-col gap-2" aria-label="Messages">
          {item.messages.map(message => {
            const mine = message.author === item.role;
            return (
              <li key={message.sequence} className={`max-w-[85%] rounded-2xl px-3 py-2 text-sm ${mine ? "self-end rounded-br-sm bg-emerald-100" : "self-start rounded-bl-sm bg-stone-100"}`}>
                <p className="sr-only">{mine ? "You" : item.counterpart}:</p>
                <p className="whitespace-pre-wrap break-words">{message.body}</p>
                <p className={`mt-1 text-xs text-stone-600 ${mine ? "text-right" : ""}`}>{when(message.created_at)}</p>
              </li>
            );
          })}
        </ol>
        <div ref={end} className="scroll-mb-40" />
        <p role="status" className="sr-only">{heard}</p>
        {item.state === "open" ? <>
          <form onSubmit={send} className="sticky bottom-[calc(3.5rem_+_1px_+_env(safe-area-inset-bottom))] z-10 -mx-5 mt-4 border-t border-stone-200 bg-white px-5 py-3 sm:-mx-8 sm:px-8">
            <label htmlFor="enquiry-reply" className="sr-only">Your message</label>
            <div className="flex items-end gap-2">
              <textarea id="enquiry-reply" value={text} onChange={event => { setText(event.target.value); reference.current = ""; }} maxLength={1000} rows={2} required placeholder="Write a message" aria-describedby="enquiry-reply-hint" className="block min-w-0 flex-1 resize-none rounded-2xl border border-stone-300 px-3 py-2 text-sm" />
              <button type="submit" disabled={busy || text.trim().length < 2} className="rounded-full bg-emerald-900 px-4 py-2 text-sm font-semibold text-white disabled:opacity-60">Send</button>
            </div>
            <p id="enquiry-reply-hint" className="mt-1 text-xs text-stone-600">New messages appear here by themselves. Do not include phone numbers, emails or links.</p>
          </form>
          <button type="button" onClick={close} disabled={busy} className="mt-4 rounded-lg border border-stone-300 px-4 py-2 text-sm">Close conversation</button>
        </> : <p role="status" className="mt-6 rounded-lg bg-stone-50 p-4 text-sm text-stone-600">This enquiry is closed. {item.role === "tenant" ? "You can start a new one from the rental page." : ""}</p>}
        <OutcomePanel context="enquiry" contextId={item.id} ready={item.messages.some(message => message.author === "owner")} />
        <ReportForm subject="enquiry" subjectId={item.id} prompt={item.role === "tenant" ? "Report a problem with this owner" : `Report a problem with ${item.counterpart}`} />
      </>}
      {problem && <p role="alert" className="mt-6 text-sm text-red-900">{problem}</p>}
    </>
  );
}
