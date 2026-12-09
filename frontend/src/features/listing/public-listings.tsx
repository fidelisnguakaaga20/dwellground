"use client";

import Link from "next/link";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { currentAccount } from "@/lib/auth-api";
import { formatNaira } from "@/lib/money";
import { ListingReport } from "@/features/moderation/reports";
import { ContactPanel } from "./contact-panel";
import { FILTERS, type Query } from "./filters";

type Amenity = "present" | "absent" | "unknown";
type PropertyType = "self_contained" | "flat" | "house";
type Furnishing = keyof typeof furnishings;
type Charge = { category: keyof typeof charges; amount_kobo: number | null; mandatory: boolean; refundability: "non_refundable" | "refundable" | null; frequency: "once" | "monthly" | "yearly" | null; due_before_move_in_kobo: number | null };
type Check = { category: keyof typeof checks; checked_month: string };
type Costs = { annual_equivalent_rent_kobo: number | null; required_upfront_rent_kobo: number | null; mandatory_non_rent_upfront_kobo: number | null; required_refundable_deposits_kobo: number | null; optional_upfront_kobo: number | null; total_mandatory_move_in_kobo: number | null; complete: boolean };
export type Listing = { id: string; neighbourhood: string; property_type: PropertyType; bedrooms: number | null; bathrooms: number | null; furnishing: Furnishing | null;
  water_supply: Amenity; electricity_connection: Amenity; parking: Amenity; fenced_compound: Amenity; security_presence: Amenity; internet_connection: Amenity;
  rent_amount_kobo: number | null; rent_period: "month" | "year" | null; upfront_periods: number | null; available_from: string | null;
  charges: Charge[]; costs: Costs; photo_ids: string[]; checks: Check[]; availability_confirmed_on: string; contact_options: ("phone" | "whatsapp")[]; viewing_address_shared: boolean };
export type Summary = Pick<Listing, "id" | "neighbourhood" | "property_type" | "bedrooms" | "bathrooms" | "furnishing" | "rent_amount_kobo" | "rent_period" | "available_from" | "checks" | "availability_confirmed_on" | "water_supply" | "electricity_connection"> & {
  annual_equivalent_rent_kobo: number | null; total_mandatory_move_in_kobo: number | null; photo_id: string | null; photo_count: number };
type Page = { items: Summary[]; page: number; has_more: boolean; complete: boolean; area_supported: boolean };
type Area = { id: string; label: string };

const types: Record<PropertyType, string> = { self_contained: "Self-contained", flat: "Flat", house: "House" };
const furnishings = { unfurnished: "Unfurnished", semi_furnished: "Semi-furnished", furnished: "Furnished" };
const amenities = { water_supply: "Water supply", electricity_connection: "Electricity connection", parking: "Parking", fenced_compound: "Fenced compound", security_presence: "Security presence", internet_connection: "Internet connection" } as const;
const charges = { caution_deposit: "Caution deposit", service: "Service charge", agreement: "Agreement fee", estate: "Estate charge", utility_deposit: "Utility deposit", other: "Other charge" };
const checks = { identity: "Identity reviewed", letting_authority: "Letting authority reviewed", photo_location: "Photos and location checked", property_visit: "Property visited" };
const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const DISCLAIMER = "Checks describe specific reviews on the dates shown. They do not guarantee legal title, ownership, safety or freedom from fraud.";
const SAFETY = "Never pay any money before you have seen the house and met the owner.";

function month(value: string) { const [year, number] = value.split("-"); return `${months[Number(number) - 1]} ${year}`; }
function day(value: string) { return new Date(`${value}T00:00:00Z`).toLocaleDateString("en-NG", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" }); }
function rooms(bedrooms: number | null) { return bedrooms === null ? "" : bedrooms === 0 ? "Studio" : `${bedrooms} bedroom${bedrooms === 1 ? "" : "s"}`; }
function rent(kobo: number | null, period: "month" | "year" | null) { return kobo === null ? "Rent not stated" : `${formatNaira(kobo)} per ${period ?? "period"}`; }
function title(item: Pick<Listing, "property_type" | "bedrooms" | "neighbourhood">) { return `${[types[item.property_type], rooms(item.bedrooms)].filter(Boolean).join(" · ")} in ${item.neighbourhood}`; }
function latest(items: Check[]) { return items.map(check => check.checked_month).sort().at(-1); }

// Plain <img>: the Next optimiser would cache photos that must vanish when a listing loses eligibility.
function Photo({ src, alt, className }: { src: string; alt: string; className: string }) {
  // eslint-disable-next-line @next/next/no-img-element
  return <img src={src} alt={alt} className={className} />;
}

function Frame({ children }: { children: ReactNode }) {
  return (
    <main className="mx-auto min-h-svh max-w-3xl px-4 py-6 sm:px-10 sm:py-16">
      <Link href="/" className="text-sm font-semibold tracking-[0.15em] text-emerald-900 focus-visible:outline-2 focus-visible:outline-offset-4">DWELLGROUND</Link>
      {children}
    </main>
  );
}

async function read<T>(url: string, signal: AbortSignal): Promise<T> {
  const response = await fetch(url, { cache: "no-store", credentials: "omit", signal });
  if (!response.ok) throw new Error(String(response.status));
  return response.json() as Promise<T>;
}

// Decision 218: the card leads with the price, then rooms and area on one line, the move-in
// total only when it differs from the rent, water and electricity, and two short labels.
const HEART = "M12 20s-7-4.4-9.3-9A5 5 0 0 1 12 6a5 5 0 0 1 9.3 5c-2.3 4.6-9.3 9-9.3 9z";
function wholeNaira(kobo: number) { return formatNaira(kobo).replace(/\.00$/, ""); }
function lagosToday() { return new Date().toLocaleDateString("en-CA", { timeZone: "Africa/Lagos" }); }
function shortDay(value: string) { return new Date(`${value}T00:00:00Z`).toLocaleDateString("en-NG", { day: "numeric", month: "short", timeZone: "UTC" }); }

export type SaveState = { kind: "guest" } | { kind: "member"; saved: boolean; busy: boolean; toggle: () => void };

function SaveHeart({ state }: { state: SaveState }) {
  const round = "absolute right-2 top-2 flex size-11 items-center justify-center rounded-full bg-white/95 text-rose-700 shadow focus-visible:outline-2 focus-visible:outline-offset-2";
  const icon = (filled: boolean) => <svg viewBox="0 0 24 24" aria-hidden="true" focusable="false" className="size-6" fill={filled ? "currentColor" : "none"} stroke="currentColor" strokeWidth="2" strokeLinejoin="round"><path d={HEART} /></svg>;
  if (state.kind === "guest") return <Link href="/login" aria-label="Sign in to save this house" className={round}>{icon(false)}</Link>;
  return <button type="button" onClick={state.toggle} disabled={state.busy} aria-pressed={state.saved} aria-label={state.saved ? "Saved. Tap to remove" : "Save this house"} className={`${round} disabled:opacity-60`}>{icon(state.saved)}</button>;
}

export function ListingCard({ item, save }: { item: Summary; save?: SaveState }) {
  const checked = latest(item.checks);
  const rooms = [types[item.property_type], item.bedrooms !== null && item.bedrooms > 0 && `${item.bedrooms} bed`, item.bathrooms !== null && `${item.bathrooms} bath`, item.neighbourhood].filter(Boolean).join(" · ");
  const extra = item.total_mandatory_move_in_kobo !== null && item.total_mandatory_move_in_kobo !== item.rent_amount_kobo;
  const now = !item.available_from || item.available_from <= lagosToday();
  const services = ([["water_supply", "💧", "Water", "No water supply"], ["electricity_connection", "⚡", "Electricity", "No electricity"]] as const)
    .filter(([name]) => item[name] !== "unknown");
  return (
    <div className="relative">
      <Link href={`/listings/${item.id}`} className="block focus-visible:outline-2 focus-visible:outline-offset-4">
        <div className="relative">
          {item.photo_id ? <Photo src={`/api/v1/listings/${item.id}/photos/${item.photo_id}`} alt="" className="aspect-video w-full bg-stone-100 object-cover" />
            : <div className="flex aspect-video items-center justify-center bg-stone-100 text-sm text-stone-600">No photo yet</div>}
          {item.photo_count > 1 && <span className="absolute bottom-2 left-2 rounded-full bg-stone-950/75 px-2.5 py-1 text-xs font-medium text-white">{item.photo_count} photos</span>}
        </div>
        <div className="space-y-1.5 p-4 text-sm">
          <p className="text-xl font-bold text-stone-950">{item.rent_amount_kobo === null ? "Rent not stated" : `${wholeNaira(item.rent_amount_kobo)} a ${item.rent_period ?? "period"}`}
            {item.rent_period === "month" && item.annual_equivalent_rent_kobo !== null && <span className="ml-1 text-sm font-normal text-stone-600">({wholeNaira(item.annual_equivalent_rent_kobo)} a year)</span>}</p>
          <p className="font-semibold text-emerald-900">{rooms}</p>
          {extra && <p className="text-stone-700">{wholeNaira(item.total_mandatory_move_in_kobo!)} total to move in</p>}
          {services.length > 0 && <p className="flex flex-wrap gap-x-3 text-stone-700">{services.map(([name, symbol, yes, no]) => <span key={name}>{item[name] === "present" ? <><span aria-hidden="true">{symbol} </span>{yes}</> : no}</span>)}</p>}
          <p className="flex flex-wrap gap-2 pt-1 text-xs font-medium">
            <span className="rounded-full bg-emerald-50 px-2.5 py-1 text-emerald-900">{now ? "Available now" : `From ${shortDay(item.available_from!)}`}</span>
            <span className={`rounded-full px-2.5 py-1 ${item.checks.length === 0 ? "bg-amber-50 text-amber-950" : "bg-emerald-50 text-emerald-900"}`}>{item.checks.length === 0 ? "Not checked yet" : `${item.checks.length} of 4 checks${checked ? `, ${month(checked)}` : ""}`}</span>
          </p>
        </div>
      </Link>
      {save && <SaveHeart state={save} />}
    </div>
  );
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return <label className="block text-sm"><span className="font-medium">{label}</span>{children}</label>;
}

const input = "mt-1 block w-full rounded-lg border border-stone-300 bg-white px-3 py-2";

// Decision 217: renters tap an area and its houses show at once. Each area is a plain link,
// so it works without JavaScript and every search has a shareable address; the other
// filters stay a plain GET form, folded under "More filters".
function AreaButtons({ query, areas }: { query: Query; areas: Area[] | null }) {
  const chip = "block rounded-full border-2 px-4 py-2 text-sm font-semibold focus-visible:outline-2 focus-visible:outline-offset-2";
  const link = (area: string | undefined) => `/listings${address({ ...query, area, page: undefined })}`;
  const choices = [{ id: "", label: "All areas" }, ...(areas ?? [])];
  return (
    <nav aria-label="Areas" className="mt-4">
      <p className="text-sm font-medium">Tap an area</p>
      <ul className="mt-2 flex flex-wrap gap-2">{choices.map(area => {
        const current = (query.area ?? "") === area.id;
        return <li key={area.id || "all"}><Link href={link(area.id || undefined)} aria-current={current ? "page" : undefined}
          className={`${chip} ${current ? "border-emerald-900 bg-emerald-900 text-white" : "border-emerald-200 bg-white text-emerald-950"}`}>{area.label}</Link></li>;
      })}</ul>
    </nav>
  );
}

function Filters({ query }: { query: Query }) {
  const open = FILTERS.some(name => !["area", "sort"].includes(name) && query[name]) || (query.sort ?? "newest") !== "newest";
  return (
    <details open={open} className="mt-3 rounded-2xl border border-stone-200 bg-white">
      <summary className="cursor-pointer px-4 py-3 text-sm font-semibold text-emerald-900">More filters</summary>
      <form method="get" action="/listings" aria-label="Search rentals" className="grid gap-4 px-4 pb-4 sm:grid-cols-2">
        {query.area && <input type="hidden" name="area" value={query.area} />}
        <Field label="Property type">
          <select name="property_type" defaultValue={query.property_type ?? ""} className={input}>
            <option value="">Any type</option>
            {(Object.keys(types) as PropertyType[]).map(value => <option key={value} value={value}>{types[value]}</option>)}
          </select>
        </Field>
        <Field label="Bedrooms at least">
          <select name="min_bedrooms" defaultValue={query.min_bedrooms ?? ""} className={input}>
            <option value="">Any</option>
            <option value="0">Studio or more</option>
            {[1, 2, 3, 4, 5].map(value => <option key={value} value={value}>{value}</option>)}
          </select>
        </Field>
        <Field label="Furnishing">
          <select name="furnishing" defaultValue={query.furnishing ?? ""} className={input}>
            <option value="">Any</option>
            {(Object.keys(furnishings) as Furnishing[]).map(value => <option key={value} value={value}>{furnishings[value]}</option>)}
          </select>
        </Field>
        <Field label="Yearly rent up to (₦)">
          <input name="max_annual_rent" type="number" inputMode="numeric" min={1} step={1} defaultValue={query.max_annual_rent ?? ""} className={input} />
        </Field>
        <Field label="Total move-in budget (₦)">
          <input name="max_move_in" type="number" inputMode="numeric" min={1} step={1} defaultValue={query.max_move_in ?? ""} className={input} />
        </Field>
        <Field label="Available by">
          <input name="available_by" type="date" defaultValue={query.available_by ?? ""} className={input} />
        </Field>
        <Field label="Sort by">
          <select name="sort" defaultValue={query.sort ?? "newest"} className={input}>
            <option value="newest">Newest</option>
            <option value="move_in">Lowest move-in total</option>
          </select>
        </Field>
        <div className="flex flex-wrap items-center gap-4 sm:col-span-2">
          <button type="submit" className="rounded-lg bg-emerald-900 px-4 py-2 text-sm font-semibold text-white focus-visible:outline-2 focus-visible:outline-offset-4">Show houses</button>
          <Link href={`/listings${query.area ? `?area=${encodeURIComponent(query.area)}` : ""}`} className="text-sm text-emerald-900 underline underline-offset-4">Clear filters</Link>
        </div>
      </form>
    </details>
  );
}

function address(query: Query, page?: number) {
  const params = new URLSearchParams();
  for (const name of FILTERS) if (query[name]) params.set(name, query[name]);
  if (page && page > 1) params.set("page", String(page));
  const text = params.toString();
  return text ? `?${text}` : "";
}

export function ListingList({ query }: { query: Query }) {
  const [result, setResult] = useState<Page | null>(null);
  const [areas, setAreas] = useState<Area[] | null>(null);
  const [problem, setProblem] = useState("");
  // Who may save: "hidden" for staff or while unknown, "guest" for visitors, else the saved ids.
  const [member, setMember] = useState<"hidden" | "guest" | Set<string>>("hidden");
  const [saving, setSaving] = useState<string | null>(null);
  const [saveProblem, setSaveProblem] = useState("");
  const search = address(query, Number(query.page) || 1);
  useEffect(() => {
    const controller = new AbortController();
    currentAccount(controller.signal).then(async account => {
      if (!account.roles.includes("tenant") || account.roles.some(role => !["tenant", "landlord"].includes(role))) return;
      const saved = await read<{ items: { property_id: string }[] }>("/api/v1/listings/saved", controller.signal).catch(() => null);
      if (saved) setMember(new Set(saved.items.map(item => item.property_id)));
    }).catch(() => { if (!controller.signal.aborted) setMember("guest"); });
    return () => controller.abort();
  }, []);
  async function toggleSaved(id: string) {
    if (!(member instanceof Set)) return;
    const save = !member.has(id);
    setSaving(id); setSaveProblem("");
    try {
      await changeSaved(id, save);
      setMember(current => { if (!(current instanceof Set)) return current; const next = new Set(current); if (save) next.add(id); else next.delete(id); return next; });
    } catch (failure) { setSaveProblem(failure instanceof Error ? failure.message : "Please try again shortly."); }
    finally { setSaving(null); }
  }
  const saveState = (id: string): SaveState | undefined => member === "hidden" ? undefined : member === "guest" ? { kind: "guest" }
    : { kind: "member", saved: member.has(id), busy: saving === id, toggle: () => void toggleSaved(id) };
  const filtered = FILTERS.some(name => name !== "sort" && query[name]);
  useEffect(() => {
    const controller = new AbortController();
    read<Page>(`/api/v1/listings${search}`, controller.signal).then(setResult).catch((failure: Error) => {
      if (!controller.signal.aborted) setProblem(failure.message === "422" ? "Some filters are not valid. Check the numbers and dates, then search again." : "Listings are unavailable right now. Please try again shortly.");
    });
    read<{ items: Area[] }>("/api/v1/areas", controller.signal).then(view => setAreas(view.items)).catch(() => { if (!controller.signal.aborted) setAreas([]); });
    return () => controller.abort();
  }, [search]);
  const page = result?.page ?? 1;
  return (
    <Frame>
      <h1 className="mt-4 text-3xl font-semibold tracking-tight">Rentals</h1>
      <p className="mt-2 text-sm text-stone-600">{SAFETY}</p>
      <AreaButtons query={query} areas={areas} />
      <Filters key={search} query={query} />
      {problem && <p role="alert" className="mt-6 text-sm text-red-900">{problem}</p>}
      {!problem && result === null && <p role="status" className="mt-6">Loading listings…</p>}
      {result && !result.area_supported && <p role="status" className="mt-6 rounded-lg bg-amber-50 p-4 text-sm leading-relaxed text-amber-950">DWELLGROUND is not open in this area yet, so it has no rentals there. We do not show other areas in its place.</p>}
      {result?.area_supported && result.items.length === 0 && <p role="status" className="mt-6 rounded-lg bg-stone-50 p-4 text-sm leading-relaxed text-stone-600">{filtered ? "No published rentals match these filters. Try a higher budget or fewer filters." : "No rentals are published yet. New houses appear here as soon as their owners list them."}</p>}
      {result && !result.complete && <p role="status" className="mt-6 text-sm text-stone-600">Results may be incomplete. Choose an area or add filters to narrow the search.</p>}
      {result?.area_supported && result.items.length > 0 && page === 1 && !result.has_more && <p className="mt-4 text-sm font-medium">{result.items.length === 1 ? "1 house" : `${result.items.length} houses`}{query.area && areas?.find(area => area.id === query.area) ? ` in ${areas.find(area => area.id === query.area)!.label}` : ""}</p>}
      {saveProblem && <p role="alert" className="mt-3 text-sm text-red-900">{saveProblem}</p>}
      <ul className="mt-3 grid gap-4 sm:grid-cols-2">
        {result?.items.map(item => <li key={item.id} className="overflow-hidden rounded-2xl border border-stone-200 bg-white shadow-sm"><ListingCard item={item} save={saveState(item.id)} /></li>)}
      </ul>
      {result && (page > 1 || result.has_more) && <nav aria-label="Pages" className="mt-6 flex gap-4 text-sm">
        {page > 1 && <Link href={`/listings${address(query, page - 1)}`} className="text-emerald-900 underline underline-offset-4">Previous page</Link>}
        {result.has_more && <Link href={`/listings${address(query, page + 1)}`} className="text-emerald-900 underline underline-offset-4">Next page</Link>}
      </nav>}
    </Frame>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return <div className="flex flex-wrap justify-between gap-2 border-b border-stone-100 py-2"><dt className="text-stone-600">{label}</dt><dd className="font-medium">{value}</dd></div>;
}

export async function changeSaved(listingId: string, save: boolean) {
  // A fresh session-bound token per change, kept only in memory.
  const token = await fetch("/api/v1/auth/csrf", { credentials: "same-origin", cache: "no-store" });
  if (!token.ok) throw new Error(String(token.status));
  const { csrf_token } = await token.json() as { csrf_token: string };
  const response = await fetch(`/api/v1/listings/${encodeURIComponent(listingId)}/saved`, {
    method: save ? "PUT" : "DELETE", credentials: "same-origin", cache: "no-store", headers: { "X-CSRF-Token": csrf_token },
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({})) as { detail?: string };
    throw new Error(body.detail ?? "Please try again shortly.");
  }
}

function SaveButton({ listingId }: { listingId: string }) {
  const [state, setState] = useState<"loading" | "guest" | "hidden" | "saved" | "unsaved">("loading");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    currentAccount(controller.signal).then(async account => {
      if (!account.roles.includes("tenant") || account.roles.some(role => !["tenant", "landlord"].includes(role))) { setState("hidden"); return; }
      const response = await fetch("/api/v1/listings/saved", { credentials: "same-origin", cache: "no-store", signal: controller.signal });
      if (!response.ok) { setState("hidden"); return; }
      const saved = await response.json() as { items: { property_id: string }[] };
      setState(saved.items.some(item => item.property_id === listingId) ? "saved" : "unsaved");
    }).catch(() => { if (!controller.signal.aborted) setState("guest"); });
    return () => controller.abort();
  }, [listingId]);
  async function toggle() {
    setBusy(true); setMessage("");
    try {
      await changeSaved(listingId, state !== "saved");
      setState(state === "saved" ? "unsaved" : "saved");
    } catch (failure) {
      setMessage(failure instanceof Error ? failure.message : "Please try again shortly.");
    } finally { setBusy(false); }
  }
  if (state === "loading" || state === "hidden") return null;
  if (state === "guest") return <p className="mt-3 text-sm"><Link href="/login" className="text-emerald-900 underline underline-offset-4">Sign in</Link> to save this rental.</p>;
  return (
    <div className="mt-3 flex flex-wrap items-center gap-3 text-sm">
      <button type="button" onClick={toggle} disabled={busy} aria-pressed={state === "saved"} className="rounded-lg border border-emerald-900 px-3 py-1.5 font-semibold text-emerald-900 disabled:opacity-60">{state === "saved" ? "Saved · Remove" : "Save rental"}</button>
      <Link href="/account/saved-listings" className="text-emerald-900 underline underline-offset-4">Saved rentals</Link>
      {message && <span role="alert" className="text-red-900">{message}</span>}
    </div>
  );
}

export function ListingDetail({ listingId, initial = null }: { listingId: string; initial?: Listing | null }) {
  const [listing, setListing] = useState<Listing | null>(initial);
  const [problem, setProblem] = useState("");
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
  const money = (kobo: number | null) => kobo === null ? "Not stated" : formatNaira(kobo);
  return (
    <Frame>
      <Link href="/listings" className="mt-8 block text-sm text-emerald-900 underline underline-offset-4">All rentals</Link>
      {problem && <p role="alert" className="mt-6 text-sm text-red-900">{problem}</p>}
      {!problem && !listing && <p role="status" className="mt-6">Loading listing…</p>}
      {listing && <article className="mt-6 space-y-8">
        <header>
          <h1 className="text-3xl font-semibold tracking-tight">{title(listing)}</h1>
          <p className="mt-2 text-lg">{rent(listing.rent_amount_kobo, listing.rent_period)}</p>
          <p className="mt-1 text-sm text-stone-600">The exact address is never shown on this page.</p>
          <SaveButton listingId={listing.id} />
        </header>
        {listing.photo_ids.length > 0 && <div className="grid gap-3 sm:grid-cols-2">{listing.photo_ids.map((photo, index) => <Photo key={photo} src={`/api/v1/listings/${listing.id}/photos/${photo}`} alt={`Photo ${index + 1} of ${listing.photo_ids.length}`} className="aspect-[4/3] w-full rounded-xl bg-stone-100 object-cover" />)}</div>}
        {listing.checks.length === 0 ? <section aria-labelledby="checks-heading" className="rounded-2xl bg-amber-50 p-5 text-sm text-amber-950">
          <h2 id="checks-heading" className="text-lg font-semibold">Not checked yet</h2>
          <p className="mt-2">The owner listed this house and confirmed it is theirs to rent. DWELLGROUND has not checked it.</p>
          <p className="mt-2">Availability confirmed: {day(listing.availability_confirmed_on)}</p>
          <p className="mt-3 font-medium">{SAFETY} If anything feels wrong, report this listing below.</p>
        </section> : <section aria-labelledby="checks-heading" className="rounded-2xl bg-emerald-50 p-5 text-sm">
          <h2 id="checks-heading" className="text-lg font-semibold">Completed checks</h2>
          <ul className="mt-3 space-y-1">{listing.checks.map(check => <li key={check.category}>{checks[check.category]}: {month(check.checked_month)}</li>)}
            <li>Availability confirmed: {day(listing.availability_confirmed_on)}</li></ul>
          <p className="mt-3 text-stone-700">{DISCLAIMER}</p>
          <p className="mt-2 font-medium">{SAFETY}</p>
        </section>}
        <ContactPanel listingId={listing.id} options={listing.contact_options} addressShared={listing.viewing_address_shared} />
        <ListingReport listingId={listing.id} />
        <section aria-labelledby="costs-heading">
          <h2 id="costs-heading" className="text-lg font-semibold">Move-in costs</h2>
          <dl className="mt-3 text-sm">
            <Row label="Rent required upfront" value={money(listing.costs.required_upfront_rent_kobo)} />
            <Row label="Other required charges" value={money(listing.costs.mandatory_non_rent_upfront_kobo)} />
            <Row label="Refundable deposits included" value={money(listing.costs.required_refundable_deposits_kobo)} />
            <Row label="Total required to move in" value={listing.costs.complete ? money(listing.costs.total_mandatory_move_in_kobo) : "Incomplete"} />
            <Row label="Optional extras" value={money(listing.costs.optional_upfront_kobo)} />
            <Row label="Agency fee" value="₦0.00" />
          </dl>
          {listing.charges.length > 0 && <ul className="mt-4 space-y-1 text-sm">{listing.charges.map((charge, index) => <li key={index}>{charges[charge.category]}: {money(charge.amount_kobo)}{charge.frequency ? `, ${charge.frequency}` : ""} · {charge.mandatory ? "required" : "optional"}{charge.refundability === "refundable" ? " · refundable" : ""}</li>)}</ul>}
        </section>
        <section aria-labelledby="details-heading">
          <h2 id="details-heading" className="text-lg font-semibold">Details</h2>
          <dl className="mt-3 text-sm">
            {listing.bathrooms !== null && <Row label="Bathrooms" value={String(listing.bathrooms)} />}
            {listing.furnishing && <Row label="Furnishing" value={furnishings[listing.furnishing]} />}
            {listing.available_from && <Row label="Available from" value={day(listing.available_from)} />}
            {(Object.keys(amenities) as (keyof typeof amenities)[]).map(name => <Row key={name} label={amenities[name]} value={listing[name] === "present" ? "Yes" : listing[name] === "absent" ? "No" : "Not stated"} />)}
          </dl>
        </section>
      </article>}
    </Frame>
  );
}
