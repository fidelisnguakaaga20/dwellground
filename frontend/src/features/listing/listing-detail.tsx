"use client";

// Decision 219: the house page answers what renters ask first, in this order: what it looks
// like (swipeable photos), what it costs in total (a plain breakdown), what is inside (one
// grid of facts), what the owner says, and how to reach the owner (a bar that stays on
// screen). Safety, checks and reporting follow, calm and short.
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { currentAccount } from "@/lib/auth-api";
import { ListingReport } from "@/features/moderation/reports";
import { ContactPanel } from "./contact-panel";
import { FLOOD_NOTE, NOT_CHECKED, QUESTIONS, says } from "./street";
import {
  amenities, changeSaved, charges, checks, day, DISCLAIMER, Frame, furnishings, lagosToday, month, Photo, read, SAFETY,
  SaveHeart, shortDay, types, wholeNaira, type Listing, type SaveState,
} from "./public-listings";

// Short names so each fact fits one line on a small phone.
const SHORT: Record<keyof typeof amenities, string> = {
  water_supply: "Water", electricity_connection: "Electricity", parking: "Parking", fenced_compound: "Fenced", security_presence: "Security guard", internet_connection: "Internet",
};
// Decision 239: plain words for what a house does not have ("Not fenced", never "No fenced").
const ABSENT: Record<keyof typeof amenities, string> = {
  water_supply: "No water", electricity_connection: "No electricity", parking: "No parking", fenced_compound: "Not fenced", security_presence: "No security guard", internet_connection: "No internet",
};
const ICONS: Record<keyof typeof amenities, string> = {
  water_supply: "💧", electricity_connection: "⚡", parking: "🚗", fenced_compound: "🧱", security_presence: "💂", internet_connection: "📶",
};

function useSave(listingId: string): [SaveState | undefined, string] {
  const [state, setState] = useState<"hidden" | "guest" | "saved" | "unsaved">("hidden");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    currentAccount(controller.signal).then(async account => {
      if (!account.roles.includes("tenant") || account.roles.some(role => !["tenant", "landlord"].includes(role))) return;
      const saved = await read<{ items: { property_id: string }[] }>("/api/v1/listings/saved", controller.signal).catch(() => null);
      if (saved) setState(saved.items.some(item => item.property_id === listingId) ? "saved" : "unsaved");
    }).catch(() => { if (!controller.signal.aborted) setState("guest"); });
    return () => controller.abort();
  }, [listingId]);
  async function toggle() {
    setBusy(true); setProblem("");
    try { await changeSaved(listingId, state !== "saved"); setState(state === "saved" ? "unsaved" : "saved"); }
    catch (failure) { setProblem(failure instanceof Error ? failure.message : "Please try again shortly."); }
    finally { setBusy(false); }
  }
  if (state === "hidden") return [undefined, problem];
  if (state === "guest") return [{ kind: "guest" }, problem];
  return [{ kind: "member", saved: state === "saved", busy, toggle: () => void toggle() }, problem];
}

function Gallery({ listing, save }: { listing: Listing; save?: SaveState }) {
  const strip = useRef<HTMLDivElement>(null);
  const [at, setAt] = useState(0);
  const count = listing.photo_ids.length;
  const go = (index: number) => strip.current?.scrollTo({ left: index * strip.current.clientWidth, behavior: "smooth" });
  if (count === 0) return <div className="relative flex aspect-[4/3] items-center justify-center rounded-xl bg-stone-100 text-sm text-stone-600">No photo yet{save && <SaveHeart state={save} />}</div>;
  return (
    <div className="relative">
      <div ref={strip} tabIndex={0} role="region" aria-label={`Photos of the house, ${count} in all`}
        onScroll={event => { const box = event.currentTarget; setAt(Math.round(box.scrollLeft / Math.max(box.clientWidth, 1))); }}
        className="flex snap-x snap-mandatory overflow-x-auto rounded-xl [scrollbar-width:none] focus-visible:outline-2 focus-visible:outline-offset-2">
        {listing.photo_ids.map((photo, index) => <Photo key={photo} lazy={index > 0} src={`/api/v1/listings/${listing.id}/photos/${photo}`} alt={`Photo ${index + 1} of ${count}`} className="aspect-[4/3] w-full flex-none snap-center bg-stone-100 object-cover" />)}
      </div>
      {count > 1 && <>
        <span className="absolute bottom-2 left-2 rounded-full bg-stone-950/75 px-2.5 py-1 text-xs font-medium text-white" aria-live="polite">{at + 1} of {count}</span>
        {at > 0 && <button type="button" aria-label="Previous photo" onClick={() => go(at - 1)} className="absolute left-2 top-1/2 flex size-10 -translate-y-1/2 items-center justify-center rounded-full bg-white/90 text-2xl leading-none text-stone-900 shadow">‹</button>}
        {at < count - 1 && <button type="button" aria-label="Next photo" onClick={() => go(at + 1)} className="absolute right-2 top-1/2 flex size-10 -translate-y-1/2 items-center justify-center rounded-full bg-white/90 text-2xl leading-none text-stone-900 shadow">›</button>}
      </>}
      {save && <SaveHeart state={save} />}
    </div>
  );
}

function plural(count: number, word: string) { return `${count} ${word}${count === 1 ? "" : "s"}`; }

function priceText(listing: Pick<Listing, "rent_amount_kobo" | "rent_period">) {
  return listing.rent_amount_kobo === null ? "Rent not stated" : `${wholeNaira(listing.rent_amount_kobo)} a ${listing.rent_period ?? "period"}`;
}

function Costs({ listing }: { listing: Listing }) {
  const costs = listing.costs;
  const periods = listing.upfront_periods ?? 1;
  const lines: { label: string; note?: string; kobo: number | null }[] = [
    { label: `Rent for ${plural(periods, listing.rent_period === "month" ? "month" : "year")}`, kobo: costs.required_upfront_rent_kobo },
  ];
  for (const charge of listing.charges) {
    if (!charge.mandatory || !charge.due_before_move_in_kobo) continue;
    const note = charge.refundability === "refundable" ? "refundable" : charge.frequency === "yearly" ? "every year" : charge.frequency === "monthly" ? "every month" : undefined;
    lines.push({ label: charges[charge.category], note, kobo: charge.due_before_move_in_kobo });
  }
  return (
    <section aria-labelledby="costs-heading" className="rounded-2xl border border-stone-200 bg-white p-4">
      <h2 id="costs-heading" className="text-base font-semibold">What you pay to move in</h2>
      <dl className="mt-2 text-sm">
        {lines.map(line => <div key={line.label} className="flex justify-between gap-3 py-1.5">
          <dt>{line.label}{line.note && <span className="text-stone-600"> ({line.note})</span>}</dt>
          <dd className="shrink-0">{line.kobo === null ? "Not stated" : wholeNaira(line.kobo)}</dd>
        </div>)}
        <div className="mt-1 flex justify-between gap-3 border-t border-stone-200 pt-2 text-base font-bold">
          <dt>Total to move in</dt>
          <dd className="shrink-0">{costs.complete && costs.total_mandatory_move_in_kobo !== null ? wholeNaira(costs.total_mandatory_move_in_kobo) : "Not complete"}</dd>
        </div>
      </dl>
      <p className="mt-2 text-xs text-stone-600">No agency fee.{costs.optional_upfront_kobo ? ` Optional extras of ${wholeNaira(costs.optional_upfront_kobo)} are not included.` : ""}</p>
    </section>
  );
}

function Facts({ listing }: { listing: Listing }) {
  const facts: { icon: string; text: string; muted?: boolean }[] = [];
  if (listing.bedrooms !== null) facts.push({ icon: "🛏", text: listing.bedrooms === 0 ? "Studio" : plural(listing.bedrooms, "bedroom") });
  if (listing.bathrooms !== null) facts.push({ icon: "🛁", text: plural(listing.bathrooms, "bathroom") });
  if (listing.furnishing) facts.push({ icon: "🛋", text: furnishings[listing.furnishing] });
  for (const name of Object.keys(amenities) as (keyof typeof amenities)[]) {
    const value = listing[name];
    facts.push(value === "present" ? { icon: ICONS[name], text: SHORT[name] }
      : { icon: ICONS[name], text: value === "absent" ? ABSENT[name] : `${SHORT[name]}: not stated`, muted: true });
  }
  return (
    <section aria-labelledby="facts-heading">
      <h2 id="facts-heading" className="text-base font-semibold">What the house has</h2>
      <ul className="mt-2 grid grid-cols-2 gap-2 text-sm">{facts.map(fact => <li key={fact.text} className={`flex items-center gap-2 rounded-lg px-3 py-2 ${fact.muted ? "bg-stone-50 text-stone-600" : "bg-emerald-50 text-emerald-950"}`}>
        <span aria-hidden="true">{fact.icon}</span>{fact.text}
      </li>)}</ul>
    </section>
  );
}

// SRS-A-004: the owner's street answers, labelled as unchecked, with renters' agreements.
// Decision 226: send the house to family or friends on WhatsApp in one tap. The message
// holds only what the public page already shows: type, area, price and the page address.
function shareText(listing: Listing, origin: string) {
  return `${types[listing.property_type]} in ${listing.neighbourhood}, ${priceText(listing)}, on DWELLGROUND: ${origin}/listings/${listing.id}`;
}

function ShareOnWhatsApp({ listing }: { listing: Listing }) {
  const link = (origin: string) => `https://wa.me/?text=${encodeURIComponent(shareText(listing, origin))}`;
  return (
    <a href={link("https://dwellground.com")} onClick={event => { event.currentTarget.href = link(window.location.origin); }} target="_blank" rel="noopener noreferrer"
      className="mt-3 inline-flex items-center gap-2 rounded-xl border border-emerald-900 px-4 py-2 text-sm font-semibold text-emerald-900 hover:bg-emerald-50 focus-visible:outline-2 focus-visible:outline-offset-2 print:hidden">
      Share on WhatsApp
    </a>
  );
}

function OwnerSays({ listing }: { listing: Listing }) {
  const answered = QUESTIONS.filter(({ fact }) => listing.street?.[fact]);
  if (answered.length === 0) return null;
  return (
    <section aria-labelledby="street-heading" className="rounded-2xl border border-stone-200 p-4">
      <h2 id="street-heading" className="text-base font-semibold">The owner says</h2>
      <p className="text-xs text-stone-600">About the house and its street. {NOT_CHECKED}</p>
      <dl className="mt-2 space-y-1.5 text-sm">{answered.map(({ fact, topic, icon }) => {
        const agreed = listing.street_agreed?.[fact] ?? 0;
        return <div key={fact} className="flex gap-2">
          <span aria-hidden="true">{icon}</span>
          <div><dt className="inline font-medium">{topic}: </dt><dd className="inline">{says(fact, listing.street![fact]!)}</dd>
            {agreed > 0 && <dd className="text-xs text-emerald-900">✓ {agreed === 1 ? "1 renter who viewed agreed" : `${agreed} renters who viewed agreed`}</dd>}
            {fact === "street_flooding" && <dd className="text-xs text-stone-600">{FLOOD_NOTE}</dd>}</div>
        </div>;
      })}</dl>
    </section>
  );
}

export function ListingDetail({ listingId, initial = null }: { listingId: string; initial?: Listing | null }) {
  const [listing, setListing] = useState<Listing | null>(initial);
  const [problem, setProblem] = useState("");
  const [save, saveProblem] = useSave(listingId);
  // Already read by the server for this page (decision 182): skip the browser read once.
  const served = useRef(initial !== null);
  useEffect(() => {
    if (served.current) { served.current = false; return; }
    const controller = new AbortController();
    read<Listing>(`/api/v1/listings/${encodeURIComponent(listingId)}`, controller.signal).then(setListing).catch((failure: Error) => {
      if (!controller.signal.aborted) setProblem(failure.message === "404" ? "This listing is not available." : "Listings are unavailable right now. Please try again shortly.");
    });
    return () => controller.abort();
  }, [listingId]);
  const now = listing && (!listing.available_from || listing.available_from <= lagosToday());
  return (
    <Frame>
      <Link href="/listings" className="mt-3 block w-fit text-sm text-emerald-900 underline underline-offset-4">‹ All rentals</Link>
      {problem && <p role="alert" className="mt-6 text-sm text-red-900">{problem}</p>}
      {!problem && !listing && <p role="status" className="mt-6">Loading listing…</p>}
      {listing && <article className="mt-3 space-y-5 pb-20">
        <Gallery listing={listing} save={save} />
        {saveProblem && <p role="alert" className="text-sm text-red-900">{saveProblem}</p>}
        <header>
          <h1 className="text-2xl font-semibold tracking-tight">{types[listing.property_type]} in {listing.neighbourhood}</h1>
          <p className="mt-1 text-2xl font-bold">{priceText(listing)}
            {listing.rent_period === "month" && listing.costs.annual_equivalent_rent_kobo !== null && <span className="ml-1 text-base font-normal text-stone-600">({wholeNaira(listing.costs.annual_equivalent_rent_kobo)} a year)</span>}</p>
          <p className="mt-2 flex flex-wrap gap-2 text-xs font-medium">
            <span className="rounded-full bg-emerald-50 px-2.5 py-1 text-emerald-900">{now ? "Available now" : `From ${shortDay(listing.available_from!)}`}</span>
            <span className={`rounded-full px-2.5 py-1 ${listing.checks.length === 0 ? "bg-amber-50 text-amber-950" : "bg-emerald-50 text-emerald-900"}`}>{listing.checks.length === 0 ? "Not checked yet" : `${listing.checks.length} of 4 checks`}</span>
            {listing.owner_replies_quickly && <span className="rounded-full bg-sky-50 px-2.5 py-1 text-sky-900">Usually replies within a day</span>}
          </p>
          <ShareOnWhatsApp listing={listing} />
        </header>
        <Costs listing={listing} />
        <Facts listing={listing} />
        <OwnerSays listing={listing} />
        {(listing.description || listing.area_description) && <section aria-labelledby="about-heading">
          <h2 id="about-heading" className="text-base font-semibold">From the owner</h2>
          {listing.description && <p className="mt-2 whitespace-pre-line text-sm leading-relaxed">{listing.description}</p>}
          {listing.area_description && <p className="mt-2 text-sm leading-relaxed"><span className="font-medium">The street: </span>{listing.area_description}</p>}
        </section>}
        <ContactPanel listingId={listing.id} options={listing.contact_options} addressShared={listing.viewing_address_shared} price={priceText(listing)} />
        {listing.checks.length === 0 ? <section aria-labelledby="checks-heading" className="rounded-2xl bg-amber-50 p-4 text-sm text-amber-950">
          <h2 id="checks-heading" className="text-base font-semibold">Not checked yet</h2>
          <p className="mt-1">The owner listed this house and confirmed it is theirs to rent. DWELLGROUND has not checked it. Availability confirmed {day(listing.availability_confirmed_on)}.</p>
          <p className="mt-2 font-medium">{SAFETY}</p>
        </section> : <section aria-labelledby="checks-heading" className="rounded-2xl bg-emerald-50 p-4 text-sm">
          <h2 id="checks-heading" className="text-base font-semibold">Completed checks</h2>
          <ul className="mt-2 space-y-1">{listing.checks.map(check => <li key={check.category}>{checks[check.category]}: {month(check.checked_month)}</li>)}
            <li>Availability confirmed: {day(listing.availability_confirmed_on)}</li></ul>
          <p className="mt-2 text-stone-700">{DISCLAIMER}</p>
          <p className="mt-2 font-medium">{SAFETY}</p>
        </section>}
        <p className="text-xs text-stone-600">The exact address is never shown on this page.</p>
        <ListingReport listingId={listing.id} />
      </article>}
    </Frame>
  );
}
