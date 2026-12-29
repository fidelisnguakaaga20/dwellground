"use client";

import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { says, type Fact } from "@/features/listing/street";
import { ActivityView } from "@/features/moderation/activity";
import { StayDemandCounts } from "@/features/stays/stay-question";
import { SHOW_SHORT_STAYS } from "@/lib/features";
import { accountMutation, currentAccount } from "@/lib/auth-api";

type Subject = "listing" | "enquiry" | "viewing";
type Reason = keyof typeof REASONS;
type Resolution = "action_taken" | "no_breach_found" | "not_enough_information";
type Report = { id: string; subject: Subject; property_id: string; reason: Reason; note: string; state: "open" | "reviewing" | "resolved" | "withdrawn"; resolution: Resolution | null; version: number; created_at: string; updated_at: string };
type CaseEvent = { sequence: number; actor: "reporter" | "administrator"; action: string; detail: string | null; staff_note: string | null; created_at: string };
type Case = Omit<Report, "updated_at"> & { reporter_name: string; reported_name: string; reported_role: "tenant" | "owner"; assigned_to_me: boolean; claimed: boolean; publication_state: string; other_open_on_listing: number; other_open_on_person: number; events: CaseEvent[] };
type Label = "not_reported" | "tenant_reported" | "owner_reported" | "confirmed_by_both" | "reviewed_confirmed" | "reviewed_not_confirmed";
type Outcome = { id: string | null; property_id: string; role: "tenant" | "owner"; label: Label; i_reported: boolean; locked: boolean; version: number };
type StaffOutcome = { id: string; property_id: string; tenant_name: string; label: Label; version: number; updated_at: string };
type Feedback = { rating: number; comment: string; created_at: string };
type FeedbackStatus = { mine: Feedback | null; can_give: boolean };
type StaffFeedback = Feedback & { viewing_id: string; property_id: string; author: "tenant" | "owner" };
type DisputedAnswer = { property_id: string; fact: Fact; answer: string; created_at: string };

export const REASONS = {
  false_availability: "The home is not actually available",
  impersonation: "Someone is pretending to be the owner or another person",
  hidden_charges: "Charges that the listing did not show",
  misleading_photos: "Photos that do not match the home",
  wrong_address: "Wrong address or location",
  suspicious_payment: "A suspicious request for money",
  abusive_conduct: "Abusive or threatening behaviour",
  unsafe_viewing: "Unsafe viewing arrangements",
} as const;
const RESOLUTIONS: Record<Resolution, string> = {
  action_taken: "We took action",
  no_breach_found: "We found no breach of our rules",
  not_enough_information: "We did not have enough information to act",
};
const REPORT_STATES: Record<Report["state"], string> = { open: "Received", reviewing: "Being reviewed", resolved: "Closed", withdrawn: "Withdrawn by you" };
const SUBJECTS: Record<Subject, string> = { listing: "Listing", enquiry: "Person in an enquiry", viewing: "Person in a viewing" };
const LABELS: Record<Label, string> = {
  not_reported: "No rental has been reported.",
  tenant_reported: "The tenant said a rental was agreed.",
  owner_reported: "The owner said a rental was agreed.",
  confirmed_by_both: "Both of you said a rental was agreed.",
  reviewed_confirmed: "Our team reviewed this and confirmed the rental.",
  reviewed_not_confirmed: "Our team reviewed this and could not confirm a rental.",
};
const STAFF_ACTIONS: Record<string, string> = { filed: "filed the report", withdrawn: "withdrew the report", claimed: "took the case", suspended_listing: "suspended the listing", resolved: "closed the case" };
const button = "rounded-lg border border-stone-300 px-4 py-2 text-sm disabled:opacity-60";
const primary = "rounded-lg bg-emerald-900 px-4 py-2 text-sm font-semibold text-white disabled:opacity-60";

function when(value: string) {
  return new Date(value).toLocaleString("en-NG", { timeZone: "Africa/Lagos", day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit" });
}

async function read<T>(url: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(url, { credentials: "same-origin", cache: "no-store", signal });
  if (response.status === 401) throw new Error("Sign in to continue.");
  if (response.status === 403) throw new Error("You do not have access to this page.");
  if (response.status === 404) throw new Error("This is not available.");
  if (!response.ok) throw new Error("This is unavailable right now. Please try again shortly.");
  return response.json() as Promise<T>;
}

function message(failure: unknown) {
  return failure instanceof Error ? failure.message : "Please try again shortly.";
}

export function ReportForm({ subject, subjectId, prompt }: { subject: Subject; subjectId: string; prompt: string }) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState<Reason | "">("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [done, setDone] = useState(false);
  // One id per report, so a retried send after a lost response never files twice.
  const reference = useRef("");
  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true); setProblem("");
    reference.current ||= crypto.randomUUID();
    try {
      await accountMutation("reports", { request_id: reference.current, subject, subject_id: subjectId, reason, note });
      setDone(true);
    } catch (failure) { setProblem(message(failure)); }
    finally { setBusy(false); }
  }
  if (done) return <p role="status" className="mt-6 rounded-lg bg-emerald-50 p-3 text-sm">Thank you. Our team reviews reports privately and the other person is not told who reported. Follow it in <Link href="/account/reports" className="text-emerald-900 underline underline-offset-4">your reports</Link>.</p>;
  return (
    <div className="mt-6 text-sm">
      {!open && <button type="button" onClick={() => setOpen(true)} className="text-red-900 underline underline-offset-4">{prompt}</button>}
      {open && <form onSubmit={submit} className="space-y-3 rounded-xl border border-stone-200 p-4">
        <h2 className="font-semibold">{prompt}</h2>
        <label className="block">What happened?
          <select value={reason} onChange={event => { setReason(event.target.value as Reason); reference.current = ""; }} required className="mt-1 block w-full rounded-lg border border-stone-300 px-3 py-2">
            <option value="">Choose a reason</option>
            {Object.entries(REASONS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select>
        </label>
        <label className="block">Details (optional)
          <textarea value={note} onChange={event => { setNote(event.target.value); reference.current = ""; }} maxLength={1000} rows={3} className="mt-1 block w-full rounded-lg border border-stone-300 px-3 py-2" />
        </label>
        <p className="text-stone-600">Describe what happened in words. Do not include phone or account numbers, emails or links. Reports are private: they are never shown publicly and the other person is not told who reported. If you are in danger, contact the police first.</p>
        <div className="flex flex-wrap gap-3">
          <button type="submit" disabled={busy || !reason} className="rounded-lg bg-red-900 px-4 py-2 font-semibold text-white disabled:opacity-60">Send report</button>
          <button type="button" onClick={() => setOpen(false)} disabled={busy} className={button}>Cancel</button>
        </div>
      </form>}
      {problem && <p role="alert" className="mt-3 text-red-900">{problem}</p>}
    </div>
  );
}

export function ListingReport({ listingId }: { listingId: string }) {
  const [allowed, setAllowed] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    currentAccount(controller.signal).then(account => {
      setAllowed(account.email_verified && account.roles.length > 0 && account.roles.every(role => ["tenant", "landlord"].includes(role)));
    }).catch(() => undefined);
    return () => controller.abort();
  }, []);
  return allowed ? <ReportForm subject="listing" subjectId={listingId} prompt="Report a problem with this listing" /> : null;
}

// Decision 240: the question waits until it makes sense (the owner replied, or the viewing is
// confirmed), unless a rental has already been reported in this conversation.
export function OutcomePanel({ context, contextId, ready = true }: { context: "enquiry" | "viewing"; contextId: string; ready?: boolean }) {
  const [item, setItem] = useState<Outcome | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    read<Outcome>(`/api/v1/auth/outcomes/${context}/${encodeURIComponent(contextId)}`, controller.signal).then(setItem).catch(() => undefined);
    return () => controller.abort();
  }, [context, contextId]);
  async function answer(rented: boolean) {
    if (!item) return;
    setBusy(true); setProblem("");
    try { setItem(await accountMutation<Outcome>("outcomes", { context, context_id: contextId, rented, expected_version: item.version })); }
    catch (failure) { setProblem(message(failure)); }
    finally { setBusy(false); }
  }
  if (!item || (!ready && item.label === "not_reported")) return null;
  return (
    <section aria-labelledby="outcome-heading" className="mt-6 rounded-xl border border-stone-200 p-4 text-sm">
      <h2 id="outcome-heading" className="font-semibold">Did you agree a rental?</h2>
      <p className="mt-2">{LABELS[item.label]}</p>
      {!item.locked && <div className="mt-3 flex flex-wrap gap-3">
        {!item.i_reported && <button type="button" onClick={() => answer(true)} disabled={busy} className={primary}>Yes, we agreed a rental</button>}
        {item.i_reported && <button type="button" onClick={() => answer(false)} disabled={busy} className={button}>Take back my answer</button>}
      </div>}
      <p className="mt-2 text-stone-600">This is private between the two of you and our team. It never appears on the listing.</p>
      {problem && <p role="alert" className="mt-2 text-red-900">{problem}</p>}
    </section>
  );
}

export function FeedbackPanel({ viewingId }: { viewingId: string }) {
  const [status, setStatus] = useState<FeedbackStatus | null>(null);
  const [rating, setRating] = useState(0);
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const url = `/api/v1/auth/viewings/${encodeURIComponent(viewingId)}/feedback`;
  useEffect(() => {
    const controller = new AbortController();
    read<FeedbackStatus>(url, controller.signal).then(setStatus).catch(() => undefined);
    return () => controller.abort();
  }, [url]);
  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true); setProblem("");
    try { setStatus(await accountMutation<FeedbackStatus>(`viewings/${viewingId}/feedback`, { rating, comment })); }
    catch (failure) { setProblem(message(failure)); }
    finally { setBusy(false); }
  }
  if (!status || (!status.mine && !status.can_give)) return null;
  return (
    <section aria-labelledby="feedback-heading" className="mt-6 rounded-xl border border-stone-200 p-4 text-sm">
      <h2 id="feedback-heading" className="font-semibold">Private feedback</h2>
      {status.mine && <p className="mt-2">You rated this viewing {status.mine.rating} out of 5{status.mine.comment ? `: "${status.mine.comment}"` : "."}</p>}
      {status.can_give && <form onSubmit={submit} className="mt-2 space-y-3">
        <fieldset><legend>How did it go? 1 is poor, 5 is excellent.</legend>
          <div className="mt-2 flex gap-3">{[1, 2, 3, 4, 5].map(value => <label key={value} className="flex items-center gap-1"><input type="radio" name="rating" value={value} checked={rating === value} onChange={() => setRating(value)} />{value}</label>)}</div>
        </fieldset>
        <label className="block">Comment (optional)<textarea value={comment} onChange={event => setComment(event.target.value)} maxLength={500} rows={2} className="mt-1 block w-full rounded-lg border border-stone-300 px-3 py-2" /></label>
        <button type="submit" disabled={busy || rating < 1} className={primary}>Send feedback</button>
      </form>}
      <p className="mt-2 text-stone-600">Only our team sees feedback. There are no public ratings. To report a problem, use the report link below.</p>
      {problem && <p role="alert" className="mt-2 text-red-900">{problem}</p>}
    </section>
  );
}

export function MyReports() {
  const [items, setItems] = useState<Report[] | null>(null);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    read<{ items: Report[] }>("/api/v1/auth/reports", controller.signal).then(view => setItems(view.items)).catch((failure: Error) => { if (!controller.signal.aborted) setProblem(failure.message); });
    return () => controller.abort();
  }, []);
  async function withdraw(item: Report) {
    setBusy(true); setProblem("");
    try {
      const next = await accountMutation<Report>(`reports/${item.id}/withdraw`, { expected_version: item.version });
      setItems(current => current?.map(entry => entry.id === next.id ? next : entry) ?? null);
    } catch (failure) { setProblem(message(failure)); }
    finally { setBusy(false); }
  }
  return (
    <>
      <h1 className="text-2xl font-semibold tracking-tight">Your reports</h1>
      <p className="mt-2 text-sm text-stone-600">Reports are private. The person or listing you reported is not told who reported, and nothing is shown publicly unless our team acts on it.</p>
      {problem && <p role="alert" className="mt-4 text-sm text-red-900">{problem}</p>}
      {items?.length === 0 && <p className="mt-6 text-sm text-stone-600">You have not filed any reports.</p>}
      <ul className="mt-6 space-y-3">{items?.map(item => (
        <li key={item.id} className="rounded-xl border border-stone-200 p-4 text-sm">
          <p className="font-medium">{REASONS[item.reason]}</p>
          <p className="mt-1 text-stone-600">{SUBJECTS[item.subject]} · {REPORT_STATES[item.state]}{item.resolution ? `: ${RESOLUTIONS[item.resolution]}` : ""} · {when(item.created_at)}</p>
          {item.note && <p className="mt-2 break-words">{item.note}</p>}
          {(item.state === "open" || item.state === "reviewing") && <button type="button" onClick={() => withdraw(item)} disabled={busy} className={`mt-3 ${button}`}>Withdraw report</button>}
        </li>
      ))}</ul>
      <Link href="/account/security" className="mt-6 inline-block text-sm text-emerald-900 underline">Back to account security</Link>
    </>
  );
}

function CaseCard({ item, busy, act }: { item: Case; busy: boolean; act: (item: Case, path: string, body: Record<string, unknown>) => void }) {
  const [resolution, setResolution] = useState<Resolution | "">("");
  const [note, setNote] = useState("");
  const handling = item.state === "reviewing" && item.assigned_to_me;
  return (
    <article className="mt-4 rounded-lg border border-stone-200 p-4 text-sm">
      <p className="font-medium">{REASONS[item.reason]} · {REPORT_STATES[item.state]}{item.resolution ? `: ${RESOLUTIONS[item.resolution]}` : ""}</p>
      <p className="mt-1 text-stone-600">{SUBJECTS[item.subject]} · reported by {item.reporter_name} about {item.reported_name} ({item.reported_role}) · {when(item.created_at)}</p>
      <p className="mt-1 text-stone-600">Listing: <Link href={`/listings/${item.property_id}`} className="text-emerald-900 underline">{item.property_id.slice(0, 8)}</Link> · publication: {item.publication_state} · other open reports on this listing: {item.other_open_on_listing}, on this person: {item.other_open_on_person}</p>
      {item.note && <p className="mt-2 break-words">&ldquo;{item.note}&rdquo;</p>}
      <ol className="mt-2 text-stone-600">{item.events.map(event => <li key={event.sequence}>{event.actor === "reporter" ? "Reporter" : "Administrator"} {STAFF_ACTIONS[event.action] ?? event.action}{event.detail ? ` (${event.detail.replaceAll("_", " ")})` : ""} · {when(event.created_at)}{event.staff_note ? ` · note: ${event.staff_note}` : ""}</li>)}</ol>
      {item.state === "open" && <button type="button" onClick={() => act(item, "claim", {})} disabled={busy} className={`mt-3 ${primary}`}>Take this case</button>}
      {item.state === "reviewing" && !item.assigned_to_me && <p className="mt-3">Another administrator is handling this case.</p>}
      {handling && <div className="mt-3 space-y-3">
        {(item.publication_state === "published" || item.publication_state === "not_published") && <div className="flex flex-wrap gap-3">
          <button type="button" onClick={() => act(item, "suspend-listing", { reason: "report_under_review" })} disabled={busy} className="rounded-lg border border-red-300 px-4 py-2 text-red-900 disabled:opacity-60">Suspend listing while reviewing</button>
          <button type="button" onClick={() => act(item, "suspend-listing", { reason: "policy_breach" })} disabled={busy} className="rounded-lg border border-red-300 px-4 py-2 text-red-900 disabled:opacity-60">Suspend listing for a policy breach</button>
        </div>}
        <label className="block">Outcome
          <select value={resolution} onChange={event => setResolution(event.target.value as Resolution)} className="mt-1 block w-full rounded-lg border border-stone-300 px-3 py-2">
            <option value="">Choose an outcome</option>
            {Object.entries(RESOLUTIONS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select>
        </label>
        <label className="block">Staff note (only administrators see it)<textarea value={note} onChange={event => setNote(event.target.value)} maxLength={500} rows={2} className="mt-1 block w-full rounded-lg border border-stone-300 px-3 py-2" /></label>
        <button type="button" onClick={() => act(item, "resolve", { resolution, staff_note: note })} disabled={busy || !resolution} className={primary}>Close case</button>
      </div>}
    </article>
  );
}

export function ModerationView() {
  const [tab, setTab] = useState<"activity" | "open" | "closed" | "outcomes" | "feedback" | "stays">("activity");
  const [cases, setCases] = useState<Case[] | null>(null);
  const [outcomes, setOutcomes] = useState<StaffOutcome[] | null>(null);
  const [feedback, setFeedback] = useState<StaffFeedback[] | null>(null);
  const [disputed, setDisputed] = useState<DisputedAnswer[]>([]);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [notice, setNotice] = useState("");
  const [round, setRound] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    const fail = (failure: Error) => { if (!controller.signal.aborted) setProblem(failure.message); };
    if (tab === "outcomes") read<{ items: StaffOutcome[] }>("/api/v1/auth/moderation/outcomes", controller.signal).then(view => setOutcomes(view.items)).catch(fail);
    else if (tab === "stays" || tab === "activity") return () => controller.abort();
    else if (tab === "feedback") read<{ items: StaffFeedback[]; disputed_answers: DisputedAnswer[] }>("/api/v1/auth/moderation/feedback", controller.signal).then(view => { setFeedback(view.items); setDisputed(view.disputed_answers); }).catch(fail);
    else read<{ items: Case[] }>(`/api/v1/auth/moderation/reports?closed=${tab === "closed"}`, controller.signal).then(view => setCases(view.items)).catch(fail);
    return () => controller.abort();
  }, [tab, round]);
  async function act(item: Case, path: string, body: Record<string, unknown>) {
    setBusy(true); setProblem(""); setNotice("");
    try {
      await accountMutation(`moderation/reports/${item.id}/${path}`, { expected_version: item.version, ...body });
      setNotice(path === "claim" ? "You are now handling this case." : path === "resolve" ? "Case closed. The reporter can see the outcome." : "Listing suspended. It is hidden and address and phone sharing have stopped.");
      setRound(value => value + 1);
    } catch (failure) { setProblem(message(failure)); }
    finally { setBusy(false); }
  }
  async function review(item: StaffOutcome, confirmed: boolean) {
    setBusy(true); setProblem(""); setNotice("");
    try {
      setOutcomes((await accountMutation<{ items: StaffOutcome[] }>(`moderation/outcomes/${item.id}/review`, { expected_version: item.version, confirmed })).items);
      setNotice("Outcome reviewed.");
    } catch (failure) { setProblem(message(failure)); }
    finally { setBusy(false); }
  }
  const tabs = { activity: "Renter activity", open: "Open reports", closed: "Closed reports", outcomes: "Rental outcomes", feedback: "Viewing feedback", stays: "Short-stay question" } as const;
  return (
    <div aria-busy={busy}>
      <h1 className="text-2xl font-semibold tracking-tight">Reports and moderation</h1>
      <p className="mt-2 text-sm leading-relaxed text-stone-600">Reports are private allegations, not findings. Never repeat them publicly. Suspend a listing at once when someone may be at risk; reinstating it needs a fresh approval.</p>
      <div role="tablist" className="mt-4 flex flex-wrap gap-2">{(Object.keys(tabs) as (keyof typeof tabs)[]).filter(key => key !== "stays" || SHOW_SHORT_STAYS).map(key => <button key={key} role="tab" aria-selected={tab === key} type="button" onClick={() => { setTab(key); setProblem(""); setNotice(""); }} className={tab === key ? primary : button}>{tabs[key]}</button>)}</div>
      {problem && <p role="alert" className="mt-4 text-sm text-red-900">{problem}</p>}
      {notice && <p role="status" className="mt-4 rounded-lg bg-emerald-50 p-3 text-sm text-emerald-950">{notice}</p>}
      {(tab === "open" || tab === "closed") && <>
        {cases?.length === 0 && <p className="mt-6 text-sm text-stone-600">No reports here.</p>}
        {cases?.map(item => <CaseCard key={`${item.id}-${item.version}`} item={item} busy={busy} act={act} />)}
      </>}
      {tab === "outcomes" && <>
        {outcomes?.length === 0 && <p className="mt-6 text-sm text-stone-600">No rental outcomes are waiting for review.</p>}
        {outcomes?.map(item => <article key={item.id} className="mt-4 rounded-lg border border-stone-200 p-4 text-sm">
          <p className="font-medium">{LABELS[item.label]}</p>
          <p className="mt-1 text-stone-600">Tenant {item.tenant_name} · listing <Link href={`/listings/${item.property_id}`} className="text-emerald-900 underline">{item.property_id.slice(0, 8)}</Link> · {when(item.updated_at)}</p>
          <div className="mt-3 flex flex-wrap gap-3">
            <button type="button" onClick={() => review(item, true)} disabled={busy} className={primary}>Confirm rental</button>
            <button type="button" onClick={() => review(item, false)} disabled={busy} className={button}>Could not confirm</button>
          </div>
        </article>)}
      </>}
      {tab === "feedback" && <>
        {/* SRS-A-004: renters who viewed said an owner's current street answer was wrong. */}
        {disputed.length > 0 && <section aria-labelledby="disputed-heading" className="mt-4 rounded-lg bg-amber-50 p-4 text-sm text-amber-950">
          <h2 id="disputed-heading" className="font-semibold">Owner answers a renter said were not right</h2>
          <ul className="mt-2 space-y-1">{disputed.map(item => <li key={`${item.property_id}-${item.fact}-${item.created_at}`}>
            {says(item.fact, item.answer)} · listing <Link href={`/listings/${item.property_id}`} className="underline">{item.property_id.slice(0, 8)}</Link> · {when(item.created_at)}
          </li>)}</ul>
        </section>}
        {feedback?.length === 0 && <p className="mt-6 text-sm text-stone-600">No feedback yet.</p>}
        {feedback?.map(item => <article key={`${item.viewing_id}-${item.author}`} className="mt-4 rounded-lg border border-stone-200 p-4 text-sm">
          <p className="font-medium">{item.rating} out of 5 from the {item.author}</p>
          {item.comment && <p className="mt-1 break-words">&ldquo;{item.comment}&rdquo;</p>}
          <p className="mt-1 text-stone-600">Listing <Link href={`/listings/${item.property_id}`} className="text-emerald-900 underline">{item.property_id.slice(0, 8)}</Link> · {when(item.created_at)}</p>
        </article>)}
      </>}
      {tab === "activity" && <ActivityView />}
      {tab === "stays" && SHOW_SHORT_STAYS && <StayDemandCounts />}
      <Link href="/account/security" className="mt-6 inline-block text-sm text-emerald-900 underline">Back to account security</Link>
    </div>
  );
}
