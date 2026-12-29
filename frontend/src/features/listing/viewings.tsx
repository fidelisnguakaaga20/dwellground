"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { accountMutation } from "@/lib/auth-api";
import { FeedbackPanel, OutcomePanel, ReportForm } from "@/features/moderation/reports";
import { StreetCheckPanel } from "./street-check";

type Side = "tenant" | "owner";
type Action = "propose" | "confirm" | "decline" | "cancel" | "attended" | "not_attended";
type Summary = { id: string; property_id: string; listing_label: string | null; counterpart: string; role: Side; state: string; starts_at: string; proposed_by: Side; version: number; actions: Action[]; needs_response: boolean; updated_at: string };
type Event = { sequence: number; actor: Side; action: string; starts_at: string; created_at: string };
type Detail = Summary & { address_shared: boolean; address_available: boolean; address_views: string[]; events: Event[] };

const ZONE = "Africa/Lagos";
const STATES: Record<string, string> = {
  requested: "Waiting for the owner", proposed: "New time suggested", confirmed: "Confirmed", declined: "Declined",
  cancelled: "Cancelled", completed: "Attended", no_show: "Did not take place", expired: "Expired: the time passed without confirmation",
};
const DONE: Record<string, string> = {
  request: "requested a viewing for", propose: "suggested", confirm: "confirmed", decline: "declined", cancel: "cancelled",
  attended: "recorded the viewing as attended", not_attended: "recorded the viewing as not attended",
};
// Quarter-hour daylight slots in Lagos time, matching the backend rule.
const TIMES = Array.from({ length: 37 }, (_, index) => {
  const minutes = 8 * 60 + index * 15;
  return `${String(Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}`;
});

export function slotLabel(value: string) {
  return new Date(value).toLocaleString("en-NG", { timeZone: ZONE, weekday: "short", day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
}

function lagosDate(offsetDays: number) {
  return new Date(Date.now() + offsetDays * 86_400_000).toLocaleDateString("en-CA", { timeZone: ZONE });
}

async function read<T>(url: string, signal: AbortSignal): Promise<T> {
  const response = await fetch(url, { credentials: "same-origin", cache: "no-store", signal });
  if (response.status === 401) throw new Error("Sign in to see your viewings.");
  if (response.status === 404) throw new Error("This viewing is not available.");
  if (!response.ok) throw new Error("Viewings are unavailable right now. Please try again shortly.");
  return response.json() as Promise<T>;
}

type Slot = { day: string; time: string };

function initialSlot(): Slot { return { day: lagosDate(2), time: "10:00" }; }

// Lagos has no daylight saving, so +01:00 is always the right offset.
function slotValue(slot: Slot) { return `${slot.day}T${slot.time}:00+01:00`; }

function SlotPicker({ prefix, slot, onChange }: { prefix: string; slot: Slot; onChange: (slot: Slot) => void }) {
  return (
    <div className="flex flex-wrap gap-3">
      <label className="block">Date<input id={`${prefix}-date`} type="date" value={slot.day} min={lagosDate(1)} max={lagosDate(30)} onChange={event => onChange({ ...slot, day: event.target.value })} required className="mt-1 block rounded-lg border border-stone-300 px-3 py-2" /></label>
      <label className="block">Time (Lagos)<select id={`${prefix}-time`} value={slot.time} onChange={event => onChange({ ...slot, time: event.target.value })} className="mt-1 block rounded-lg border border-stone-300 px-3 py-2">{TIMES.map(value => <option key={value} value={value}>{value}</option>)}</select></label>
    </div>
  );
}

function Safety() {
  return <p className="mt-4 rounded-lg bg-amber-50 p-3 text-sm text-amber-950">Stay safe: meet in daylight, bring someone with you if you can, and never pay any money before you have seen the home and its documents.</p>;
}

export function ViewingRequest({ listingId, addressShared }: { listingId: string; addressShared: boolean }) {
  const router = useRouter();
  const [slot, setSlot] = useState(initialSlot);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  // One id per chosen time, so a retried send after a lost response never creates a duplicate.
  const reference = useRef("");
  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true); setProblem("");
    reference.current ||= crypto.randomUUID();
    try {
      const created = await accountMutation<{ id: string }>("viewings", { request_id: reference.current, property_id: listingId, starts_at: slotValue(slot) });
      router.push(`/account/viewings/${created.id}`);
    } catch (failure) {
      setProblem(failure instanceof Error ? failure.message : "Please try again shortly.");
      setBusy(false);
    }
  }
  return (
    <form onSubmit={submit} className="mt-6 space-y-3 border-t border-stone-200 pt-5">
      <h3 className="font-semibold">Request a viewing</h3>
      <p className="text-stone-600">Free. Choose a daylight time at least a day ahead; the owner can confirm or suggest another time. {addressShared ? "The owner shares the exact address once the viewing is confirmed." : "The owner keeps the exact address private, so agree where to meet in a message."}</p>
      <SlotPicker prefix="viewing" slot={slot} onChange={next => { setSlot(next); reference.current = ""; }} />
      <button type="submit" disabled={busy || !slot.day} className="rounded-lg bg-emerald-900 px-4 py-2 font-semibold text-white disabled:opacity-60">Request viewing</button>
      {problem && <p role="alert" className="text-red-900">{problem}</p>}
    </form>
  );
}

function heading(item: Summary) {
  return item.role === "tenant" ? "Your viewing request" : `${item.counterpart} wants to view ${item.listing_label ?? "your rental"}`;
}

export function ViewingList() {
  const [items, setItems] = useState<Summary[] | null>(null);
  const [problem, setProblem] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    read<{ items: Summary[] }>("/api/v1/auth/viewings", controller.signal).then(view => setItems(view.items)).catch((failure: Error) => { if (!controller.signal.aborted) setProblem(failure.message); });
    return () => controller.abort();
  }, []);
  return (
    <>
      <h1 className="text-2xl font-semibold tracking-tight">Viewings</h1>
      <p className="mt-3 text-sm leading-relaxed text-stone-600">Viewing requests between tenants and owners. A viewing is not a reservation and no money is involved. Notices appear here only; no email or text message is sent.</p>
      {problem && <p role="alert" className="mt-6 text-sm text-red-900">{problem}</p>}
      {!problem && items === null && <p role="status" className="mt-6">Loading viewings…</p>}
      {items?.length === 0 && <p role="status" className="mt-6 rounded-lg bg-stone-50 p-4 text-sm text-stone-600">You have no viewings yet. <Link href="/listings" className="text-emerald-900 underline underline-offset-4">Browse rentals</Link></p>}
      <ul className="mt-6 space-y-3">
        {items?.map(item => (
          <li key={item.id}>
            <Link href={`/account/viewings/${item.id}`} className="block rounded-xl border border-stone-200 p-4 text-sm focus-visible:outline-2 focus-visible:outline-offset-4">
              <span className="font-semibold text-emerald-900">{heading(item)}</span>
              <span className="mt-1 block text-stone-600">{slotLabel(item.starts_at)} · {STATES[item.state] ?? item.state}{item.needs_response && <strong className="ml-2 rounded bg-amber-100 px-1.5 py-0.5 text-amber-950">Your response needed</strong>}</span>
            </Link>
          </li>
        ))}
      </ul>
    </>
  );
}

export function ViewingPage({ viewingId }: { viewingId: string }) {
  const [item, setItem] = useState<Detail | null>(null);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const [proposing, setProposing] = useState(false);
  const [slot, setSlot] = useState(initialSlot);
  const [address, setAddress] = useState("");
  const url = `/api/v1/auth/viewings/${encodeURIComponent(viewingId)}`;
  useEffect(() => {
    const controller = new AbortController();
    read<Detail>(url, controller.signal).then(setItem).catch((failure: Error) => { if (!controller.signal.aborted) setProblem(failure.message); });
    return () => controller.abort();
  }, [url]);
  async function reload() {
    setProblem("");
    try { setItem(await read<Detail>(url, new AbortController().signal)); }
    catch (failure) { setProblem(failure instanceof Error ? failure.message : "Please try again shortly."); }
  }
  async function act(action: Action) {
    if (!item) return;
    setBusy(true); setProblem("");
    const path = action === "attended" || action === "not_attended" ? "outcome" : action;
    const body: Record<string, unknown> = { expected_version: item.version };
    if (action === "propose") body.starts_at = slotValue(slot);
    if (path === "outcome") body.attended = action === "attended";
    try {
      setItem(await accountMutation<Detail>(`viewings/${item.id}/${path}`, body));
      setProposing(false); setAddress("");
    } catch (failure) { setProblem(failure instanceof Error ? failure.message : "Please try again shortly."); }
    finally { setBusy(false); }
  }
  async function showAddress() {
    if (!item) return;
    setBusy(true); setProblem("");
    try { setAddress((await accountMutation<{ address: string }>(`viewings/${item.id}/address`, {})).address); }
    catch (failure) { setProblem(failure instanceof Error ? failure.message : "Please try again shortly."); }
    finally { setBusy(false); }
  }
  const can = (action: Action) => item?.actions.includes(action) ?? false;
  const button = "rounded-lg border border-stone-300 px-4 py-2 text-sm disabled:opacity-60";
  return (
    <>
      <Link href="/account/viewings" className="text-sm text-emerald-900 underline underline-offset-4">All viewings</Link>
      {!problem && !item && <p role="status" className="mt-6">Loading viewing…</p>}
      {item && <>
        <h1 className="mt-4 text-2xl font-semibold tracking-tight">{heading(item)}</h1>
        <p className="mt-2 text-lg">{slotLabel(item.starts_at)}</p>
        <p className="mt-1 text-sm text-stone-600">{STATES[item.state] ?? item.state}{item.state === "proposed" && (item.proposed_by === item.role ? " by you; waiting for a reply" : ` by ${item.role === "tenant" ? "the owner" : item.counterpart}; please confirm or suggest another time`)}{item.role === "tenant" && <> · <Link href={`/listings/${item.property_id}`} className="text-emerald-900 underline underline-offset-4">View rental</Link></>}</p>
        <div className="mt-6 flex flex-wrap gap-3">
          {can("confirm") && <button type="button" onClick={() => act("confirm")} disabled={busy} className="rounded-lg bg-emerald-900 px-4 py-2 text-sm font-semibold text-white disabled:opacity-60">Confirm this time</button>}
          {can("propose") && <button type="button" onClick={() => setProposing(value => !value)} disabled={busy} className={button}>Suggest another time</button>}
          {can("decline") && <button type="button" onClick={() => act("decline")} disabled={busy} className={button}>Decline</button>}
          {can("cancel") && <button type="button" onClick={() => act("cancel")} disabled={busy} className={button}>Cancel viewing</button>}
          {can("attended") && <button type="button" onClick={() => act("attended")} disabled={busy} className="rounded-lg bg-emerald-900 px-4 py-2 text-sm font-semibold text-white disabled:opacity-60">The viewing happened</button>}
          {can("not_attended") && <button type="button" onClick={() => act("not_attended")} disabled={busy} className={button}>It did not happen</button>}
        </div>
        {proposing && <form onSubmit={event => { event.preventDefault(); void act("propose"); }} className="mt-4 space-y-3 rounded-xl border border-stone-200 p-4 text-sm">
          <SlotPicker prefix="propose" slot={slot} onChange={setSlot} />
          <button type="submit" disabled={busy || !slot.day} className="rounded-lg bg-emerald-900 px-4 py-2 font-semibold text-white disabled:opacity-60">Send suggested time</button>
        </form>}
        {item.role === "tenant" && <section aria-labelledby="address-heading" className="mt-6 rounded-xl border border-stone-200 p-4 text-sm">
          <h2 id="address-heading" className="font-semibold">Address</h2>
          {!item.address_shared && <p className="mt-2">The owner keeps the exact address private. Agree a safe place to meet in a message.</p>}
          {item.address_shared && !item.address_available && <p className="mt-2">The exact address is shared once the viewing is confirmed.</p>}
          {item.address_available && !address && <button type="button" onClick={showAddress} disabled={busy} className="mt-2 rounded-lg border border-emerald-900 px-3 py-1.5 font-semibold text-emerald-900 disabled:opacity-60">Show exact address</button>}
          {address && <p role="status" className="mt-2 rounded-lg bg-emerald-50 p-3"><span className="font-semibold">{address}</span>. The owner can see when you viewed it. Once seen, it cannot be taken back.</p>}
        </section>}
        {item.role === "owner" && <section aria-labelledby="address-heading" className="mt-6 rounded-xl border border-stone-200 p-4 text-sm">
          <h2 id="address-heading" className="font-semibold">Address</h2>
          <p className="mt-2">{item.address_shared ? "You share the exact address with tenants once a viewing is confirmed." : "You keep the exact address private. You can change this in your listing, or agree where to meet in a message."}</p>
          {item.address_views.length > 0 && <p className="mt-2">{item.counterpart} viewed the address: {item.address_views.map(slotLabel).join(", ")}.</p>}
        </section>}
        <Safety />
        <section aria-labelledby="history-heading" className="mt-6 text-sm">
          <h2 id="history-heading" className="font-semibold">History</h2>
          <ol className="mt-2 space-y-1 text-stone-700">{item.events.map(event => <li key={event.sequence}>{event.actor === item.role ? "You" : item.role === "tenant" ? "The owner" : item.counterpart} {DONE[event.action] ?? event.action}{["request", "propose", "confirm"].includes(event.action) ? ` ${slotLabel(event.starts_at)}` : ""} · {slotLabel(event.created_at)}</li>)}</ol>
        </section>
        <FeedbackPanel key={item.version} viewingId={item.id} />
        {item.role === "tenant" && <StreetCheckPanel key={`street-${item.version}`} viewingId={item.id} />}
        <OutcomePanel context="viewing" contextId={item.id} ready={item.events.some(event => event.action === "confirm")} />
        <ReportForm subject="viewing" subjectId={item.id} prompt={item.role === "tenant" ? "Report a problem with this owner or viewing" : `Report a problem with ${item.counterpart} or this viewing`} />
        <button type="button" onClick={() => void reload()} disabled={busy} className={`mt-6 ${button}`}>Check for changes</button>
      </>}
      {problem && <p role="alert" className="mt-6 text-sm text-red-900">{problem}</p>}
    </>
  );
}
