"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { accountMutation, currentAccount } from "@/lib/auth-api";
import { ViewingRequest } from "./viewings";

type Channel = "phone" | "whatsapp";
type Reader = "loading" | "guest" | "hidden" | "unconfirmed" | "ready";

// Decision 242: one tap adds a common question; the renter can still edit or add to it.
const QUICK = ["Is it still available?", "Can I see it this week?", "Is the water supply steady?", "Is the rent negotiable?"];

const labels: Record<Channel, string> = { phone: "Show phone number", whatsapp: "Show WhatsApp number" };
const action = "inline-flex items-center rounded-lg bg-emerald-900 px-4 py-2 font-semibold text-white hover:bg-emerald-950 focus-visible:outline-2 focus-visible:outline-offset-2";

// Decision 226: one tap to call, or to open WhatsApp with a short greeting that names the house.
export function whatsappChat(phone: string, pageUrl: string) {
  const greeting = `Hello, I saw your house on DWELLGROUND and I am interested: ${pageUrl}`;
  return `https://wa.me/${phone.replace(/\D/g, "")}?text=${encodeURIComponent(greeting)}`;
}

async function revealContact(listingId: string, channel: Channel) {
  // A fresh session-bound token per reveal, kept only in memory.
  const token = await fetch("/api/v1/auth/csrf", { credentials: "same-origin", cache: "no-store" });
  if (!token.ok) throw new Error("Please try again shortly.");
  const { csrf_token } = await token.json() as { csrf_token: string };
  const response = await fetch(`/api/v1/listings/${encodeURIComponent(listingId)}/contact`, {
    method: "POST", credentials: "same-origin", cache: "no-store",
    headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf_token }, body: JSON.stringify({ channel }),
  });
  const body = await response.json().catch(() => ({})) as { detail?: string; phone?: string };
  if (!response.ok || !body.phone) throw new Error(body.detail ?? "Please try again shortly.");
  return body.phone;
}

export function ContactPanel({ listingId, options, addressShared, price }: { listingId: string; options: Channel[]; addressShared: boolean; price?: string }) {
  const router = useRouter();
  const pathname = usePathname();
  const [reader, setReader] = useState<Reader>("loading");
  // SRS-A-005: questions need only a confirmed email; the number and viewings need a phone.
  const [phoneNeeded, setPhoneNeeded] = useState(false);
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [shown, setShown] = useState<{ channel: Channel; phone: string } | null>(null);
  // Decision 239: the price bar steps aside while the contact box is on screen, so it never
  // covers the viewing button.
  const [contactInView, setContactInView] = useState(false);
  // One id per question, so a retried send after a lost response never creates a duplicate.
  const reference = useRef<string>("");
  useEffect(() => {
    const controller = new AbortController();
    currentAccount(controller.signal).then(async account => {
      if (!account.roles.includes("tenant") || account.roles.some(role => !["tenant", "landlord"].includes(role))) { setReader("hidden"); return; }
      if (!account.email_verified) { setReader("unconfirmed"); return; }
      if (account.phone_verified) { setReader("ready"); return; }
      // Decision 214: a phone is needed only once real texts can be sent.
      const phone = await fetch("/api/v1/auth/phone-verification", { cache: "no-store", credentials: "same-origin", signal: controller.signal }).then(response => response.ok ? response.json() as Promise<{ sms_available?: boolean }> : { sms_available: true });
      if (controller.signal.aborted) return;
      setPhoneNeeded(Boolean(phone.sms_available));
      setReader("ready");
    }).catch(() => { if (!controller.signal.aborted) setReader("guest"); });
    return () => controller.abort();
  }, []);
  useEffect(() => {
    const section = document.getElementById("contact");
    if (!section || !("IntersectionObserver" in window)) return;
    const observer = new IntersectionObserver(([entry]) => setContactInView(entry.isIntersecting), { threshold: 0.05 });
    observer.observe(section);
    return () => observer.disconnect();
  }, [reader]);
  async function ask(event: FormEvent) {
    event.preventDefault();
    setBusy(true); setProblem("");
    reference.current ||= crypto.randomUUID();
    try {
      const created = await accountMutation<{ id: string }>("enquiries", { request_id: reference.current, property_id: listingId, body: question });
      router.push(`/account/enquiries/${created.id}`);
    } catch (failure) {
      setProblem(failure instanceof Error ? failure.message : "Please try again shortly.");
      setBusy(false);
    }
  }
  async function reveal(channel: Channel) {
    setBusy(true); setProblem("");
    try { setShown({ channel, phone: await revealContact(listingId, channel) }); }
    catch (failure) { setProblem(failure instanceof Error ? failure.message : "Please try again shortly."); }
    finally { setBusy(false); }
  }
  // Decision 219: a bar above the bottom menu keeps the price and the contact button in reach.
  function jump() {
    document.getElementById("contact")?.scrollIntoView({ behavior: "smooth", block: "start" });
    document.getElementById("enquiry-question")?.focus({ preventScroll: true });
  }
  if (reader === "loading" || reader === "hidden") return null;
  return (<>
    {price && !contactInView && <div className="fixed inset-x-0 bottom-[calc(3.5rem+env(safe-area-inset-bottom))] z-30 border-t border-stone-200 bg-white px-4 py-2 shadow-[0_-2px_8px_rgba(0,0,0,0.06)] print:hidden">
      <div className="mx-auto flex max-w-3xl items-center justify-between gap-3">
        <p className="min-w-0 truncate text-base font-bold">{price}</p>
        <button type="button" onClick={jump} className="shrink-0 rounded-xl bg-orange-700 px-4 py-2.5 text-sm font-semibold text-white hover:bg-orange-800 focus-visible:outline-2 focus-visible:outline-offset-2">Contact owner</button>
      </div>
    </div>}
    <section id="contact" aria-labelledby="contact-heading" className="scroll-mt-4 rounded-2xl border border-stone-200 p-5 text-sm">
      <h2 id="contact-heading" className="text-lg font-semibold">Contact the owner or arrange a viewing</h2>
      {reader === "guest" && <p className="mt-3"><Link href="/login" className="text-emerald-900 underline underline-offset-4">Sign in</Link> as a tenant to ask a question or request a viewing. Both are free.</p>}
      {reader === "unconfirmed" && <p className="mt-3"><Link href="/verify-email" className="text-emerald-900 underline underline-offset-4">Confirm your email address</Link> to ask the owner a question. It is free.</p>}
      {reader === "ready" && <>
        <form onSubmit={ask} className="mt-3 space-y-2">
          <label htmlFor="enquiry-question" className="block font-medium">Ask a question</label>
          <div role="group" aria-label="Quick questions" className="flex flex-wrap gap-2">{QUICK.map(text => <button key={text} type="button" onClick={() => { setQuestion(current => current.includes(text) ? current : (current.trim() ? `${current.trim()} ${text}` : text)); reference.current = ""; }} className="rounded-full border border-stone-300 bg-white px-3 py-1 text-xs font-medium hover:bg-stone-50">{text}</button>)}</div>
          <textarea id="enquiry-question" value={question} onChange={event => { setQuestion(event.target.value); reference.current = ""; }} maxLength={1000} rows={3} required className="block w-full rounded-lg border border-stone-300 px-3 py-2" />
          <p className="text-stone-600">Do not include phone numbers, emails or links. The owner sees only your first name.</p>
          <button type="submit" disabled={busy || question.trim().length < 2} className="rounded-lg bg-emerald-900 px-4 py-2 font-semibold text-white disabled:opacity-60">Send question</button>
        </form>
        {phoneNeeded && <div className="mt-5 space-y-2 rounded-lg bg-stone-50 p-3">
          <p>To see the owner&apos;s phone number or book a viewing, confirm your phone number first. It takes a minute, and we bring you back here.</p>
          <Link href={`/verify-phone?next=${encodeURIComponent(`${pathname}#contact`)}`} className={action}>Confirm my phone</Link>
        </div>}
        {!phoneNeeded && options.length > 0 && <div className="mt-5 space-y-2">
          <p>The owner has chosen to share a phone number. Each time you view it, the owner can see your first name and when.</p>
          <div className="flex flex-wrap gap-3">{options.map(channel => <button key={channel} type="button" onClick={() => reveal(channel)} disabled={busy} className="rounded-lg border border-emerald-900 px-3 py-1.5 font-semibold text-emerald-900 disabled:opacity-60">{labels[channel]}</button>)}</div>
          {shown && <div role="status" className="space-y-3 rounded-lg bg-emerald-50 p-3">
            <p><span className="font-semibold">{shown.phone}</span>{shown.channel === "whatsapp" ? " (WhatsApp)" : ""}. Once seen, a number cannot be taken back; the owner can only stop future views.</p>
            {shown.channel === "phone"
              ? <a href={`tel:${shown.phone}`} className={action}>Call the owner</a>
              : <a href={whatsappChat(shown.phone, window.location.href)} target="_blank" rel="noopener noreferrer" className={action}>Open in WhatsApp</a>}
          </div>}
        </div>}
        {!phoneNeeded && <ViewingRequest listingId={listingId} addressShared={addressShared} />}
      </>}
      {problem && <p role="alert" className="mt-3 text-red-900">{problem}</p>}
    </section>
  </>);
}
