"use client";

import Link from "next/link";
import { useEffect, useState, type ReactNode } from "react";
import { currentAccount } from "@/lib/auth-api";
import { formatNaira } from "@/lib/money";
import { FILTERS, type Query } from "./filters";
import { HouseAlerts } from "./house-alerts";
import type { Fact } from "./street";

type Amenity = "present" | "absent" | "unknown";
type PropertyType = "self_contained" | "flat" | "house";
type Furnishing = keyof typeof furnishings;
type Charge = { category: keyof typeof charges; amount_kobo: number | null; mandatory: boolean; refundability: "non_refundable" | "refundable" | null; frequency: "once" | "monthly" | "yearly" | null; due_before_move_in_kobo: number | null };
type Check = { category: keyof typeof checks; checked_month: string };
type Costs = { annual_equivalent_rent_kobo: number | null; required_upfront_rent_kobo: number | null; mandatory_non_rent_upfront_kobo: number | null; required_refundable_deposits_kobo: number | null; optional_upfront_kobo: number | null; total_mandatory_move_in_kobo: number | null; complete: boolean };
export type Listing = { id: string; neighbourhood: string; property_type: PropertyType; bedrooms: number | null; bathrooms: number | null; furnishing: Furnishing | null;
  water_supply: Amenity; electricity_connection: Amenity; parking: Amenity; fenced_compound: Amenity; security_presence: Amenity; internet_connection: Amenity;
  rent_amount_kobo: number | null; rent_period: "month" | "year" | null; upfront_periods: number | null; available_from: string | null;
  charges: Charge[]; costs: Costs; photo_ids: string[]; checks: Check[]; availability_confirmed_on: string; contact_options: ("phone" | "whatsapp")[]; viewing_address_shared: boolean; description?: string | null; area_description?: string | null; street?: Partial<Record<Fact, string>>; street_agreed?: Partial<Record<Fact, number>>; owner_replies_quickly?: boolean };
export type Summary = Pick<Listing, "id" | "neighbourhood" | "property_type" | "bedrooms" | "bathrooms" | "furnishing" | "rent_amount_kobo" | "rent_period" | "available_from" | "checks" | "availability_confirmed_on" | "water_supply" | "electricity_connection"> & {
  annual_equivalent_rent_kobo: number | null; total_mandatory_move_in_kobo: number | null; photo_id: string | null; photo_count: number };
type Page = { items: Summary[]; page: number; has_more: boolean; complete: boolean; area_supported: boolean };
type Area = { id: string; label: string };

export const types: Record<PropertyType, string> = { self_contained: "Self-contained", flat: "Flat", house: "House" };
export const furnishings = { unfurnished: "Unfurnished", semi_furnished: "Semi-furnished", furnished: "Furnished" };
export const amenities = { water_supply: "Water supply", electricity_connection: "Electricity connection", parking: "Parking", fenced_compound: "Fenced compound", security_presence: "Security presence", internet_connection: "Internet connection" } as const;
export const charges = { caution_deposit: "Caution deposit", service: "Service charge", agreement: "Agreement fee", estate: "Estate charge", utility_deposit: "Utility deposit", other: "Other charge" };
export const checks = { identity: "Identity reviewed", letting_authority: "Letting authority reviewed", photo_location: "Photos and location checked", property_visit: "Property visited" };
const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
export const DISCLAIMER = "Checks describe specific reviews on the dates shown. They do not guarantee legal title, ownership, safety or freedom from fraud.";
export const SAFETY = "Never pay any money before you have seen the house and met the owner.";

export function month(value: string) { const [year, number] = value.split("-"); return `${months[Number(number) - 1]} ${year}`; }
export function day(value: string) { return new Date(`${value}T00:00:00Z`).toLocaleDateString("en-NG", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" }); }
export function latest(items: Check[]) { return items.map(check => check.checked_month).sort().at(-1); }

// Plain <img>: the Next optimiser would cache photos that must vanish when a listing loses eligibility.
export function Photo({ src, alt, className, lazy }: { src: string; alt: string; className: string; lazy?: boolean }) {
  // eslint-disable-next-line @next/next/no-img-element
  return <img src={src} alt={alt} className={className} loading={lazy ? "lazy" : undefined} />;
}

export function Frame({ children }: { children: ReactNode }) {
  return (
    <main className="mx-auto min-h-svh max-w-3xl px-4 py-6 sm:px-10 sm:py-16">
      <Link href="/" className="text-sm font-semibold tracking-[0.15em] text-emerald-900 focus-visible:outline-2 focus-visible:outline-offset-4">DWELLGROUND</Link>
      {children}
    </main>
  );
}

export async function read<T>(url: string, signal: AbortSignal): Promise<T> {
  const response = await fetch(url, { cache: "no-store", credentials: "omit", signal });
  if (!response.ok) throw new Error(String(response.status));
  return response.json() as Promise<T>;
}

// Decision 218: the card leads with the price, then rooms and area on one line, the move-in
// total only when it differs from the rent, water and electricity, and two short labels.
const HEART = "M12 20s-7-4.4-9.3-9A5 5 0 0 1 12 6a5 5 0 0 1 9.3 5c-2.3 4.6-9.3 9-9.3 9z";
export function wholeNaira(kobo: number) { return formatNaira(kobo).replace(/\.00$/, ""); }
export function lagosToday() { return new Date().toLocaleDateString("en-CA", { timeZone: "Africa/Lagos" }); }
export function shortDay(value: string) { return new Date(`${value}T00:00:00Z`).toLocaleDateString("en-NG", { day: "numeric", month: "short", timeZone: "UTC" }); }

export type SaveState = { kind: "guest" } | { kind: "member"; saved: boolean; busy: boolean; toggle: () => void };

export function SaveHeart({ state, inline }: { state: SaveState; inline?: boolean }) {
  const round = `${inline ? "shrink-0 border border-stone-200" : "absolute right-2 top-2"} flex size-11 items-center justify-center rounded-full bg-white/95 text-rose-700 shadow focus-visible:outline-2 focus-visible:outline-offset-2`;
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

// Decision 242: budget and bedrooms are one tap away, like the areas; no typing numbers.
const BUDGETS = [["", "Any price"], ["500000", "Up to ₦500k"], ["1000000", "Up to ₦1m"], ["2000000", "Up to ₦2m"], ["3000000", "Up to ₦3m"]] as const;
const ROOMS = [["", "Any"], ["1", "1+ bed"], ["2", "2+ bed"], ["3", "3+ bed"]] as const;

function QuickChoices({ query }: { query: Query }) {
  // One swipeable row keeps the first house's price on the first screen (decision 218).
  const chip = "block whitespace-nowrap rounded-full border px-3 py-1.5 text-sm font-medium focus-visible:outline-2 focus-visible:outline-offset-2";
  const group = (title: string, name: "max_annual_rent" | "min_bedrooms", choices: readonly (readonly [string, string])[]) => (
    <nav aria-label={title}>
      <ul className="flex gap-2">{choices.map(([value, label]) => {
        const current = (query[name] ?? "") === value;
        return <li key={value || "any"}><Link href={`/listings${address({ ...query, [name]: value || undefined, page: undefined })}`} aria-current={current ? "page" : undefined}
          className={`${chip} ${current ? "border-emerald-900 bg-emerald-900 text-white" : "border-stone-300 bg-white text-stone-900"}`}>{label}</Link></li>;
      })}</ul>
    </nav>
  );
  return <div className="-mx-1 mt-2 flex gap-4 overflow-x-auto px-1 pb-1">{group("Yearly rent", "max_annual_rent", BUDGETS)}{group("Bedrooms", "min_bedrooms", ROOMS)}</div>;
}

function Filters({ query }: { query: Query }) {
  const open = FILTERS.some(name => !["area", "sort", "max_annual_rent", "min_bedrooms"].includes(name) && query[name]) || (query.sort ?? "newest") !== "newest";
  return (
    <details open={open} className="mt-2 rounded-2xl border border-stone-200 bg-white">
      <summary className="cursor-pointer px-4 py-2 text-sm font-semibold text-emerald-900">More filters</summary>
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
      <QuickChoices query={query} />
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
      {member !== "hidden" && result?.area_supported && <HouseAlerts query={query} areas={areas} member={member === "guest" ? "guest" : "member"} />}
    </Frame>
  );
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
