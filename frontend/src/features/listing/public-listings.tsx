"use client";

import Link from "next/link";
import { useEffect, useState, type ReactNode } from "react";
import { formatNaira } from "@/lib/money";

type Amenity = "present" | "absent" | "unknown";
type PropertyType = "self_contained" | "flat" | "house";
type Charge = { category: keyof typeof charges; amount_kobo: number | null; mandatory: boolean; refundability: "non_refundable" | "refundable" | null; frequency: "once" | "monthly" | "yearly" | null; due_before_move_in_kobo: number | null };
type Check = { category: keyof typeof checks; checked_month: string };
type Costs = { annual_equivalent_rent_kobo: number | null; required_upfront_rent_kobo: number | null; mandatory_non_rent_upfront_kobo: number | null; required_refundable_deposits_kobo: number | null; optional_upfront_kobo: number | null; total_mandatory_move_in_kobo: number | null; complete: boolean };
type Listing = { id: string; neighbourhood: string; property_type: PropertyType; bedrooms: number | null; bathrooms: number | null; furnishing: keyof typeof furnishings | null;
  water_supply: Amenity; electricity_connection: Amenity; parking: Amenity; fenced_compound: Amenity; security_presence: Amenity; internet_connection: Amenity;
  rent_amount_kobo: number | null; rent_period: "month" | "year" | null; upfront_periods: number | null; available_from: string | null;
  charges: Charge[]; costs: Costs; photo_ids: string[]; checks: Check[]; availability_confirmed_on: string };
type Summary = Pick<Listing, "id" | "neighbourhood" | "property_type" | "bedrooms" | "rent_amount_kobo" | "rent_period"> & { total_mandatory_move_in_kobo: number | null; photo_id: string | null };

const types: Record<PropertyType, string> = { self_contained: "Self-contained", flat: "Flat", house: "House" };
const furnishings = { unfurnished: "Unfurnished", semi_furnished: "Semi-furnished", furnished: "Furnished" };
const amenities = { water_supply: "Water supply", electricity_connection: "Electricity connection", parking: "Parking", fenced_compound: "Fenced compound", security_presence: "Security presence", internet_connection: "Internet connection" } as const;
const charges = { caution_deposit: "Caution deposit", service: "Service charge", agreement: "Agreement fee", estate: "Estate charge", utility_deposit: "Utility deposit", other: "Other charge" };
const checks = { identity: "Identity reviewed", letting_authority: "Letting authority reviewed", photo_location: "Photos and location checked", property_visit: "Property visited" };
const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const DISCLAIMER = "Checks describe specific reviews on the dates shown. They do not guarantee legal title, ownership, safety or freedom from fraud.";

function month(value: string) { const [year, number] = value.split("-"); return `${months[Number(number) - 1]} ${year}`; }
function day(value: string) { return new Date(`${value}T00:00:00Z`).toLocaleDateString("en-NG", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" }); }
function rooms(bedrooms: number | null) { return bedrooms === null ? "" : bedrooms === 0 ? "Studio" : `${bedrooms} bedroom${bedrooms === 1 ? "" : "s"}`; }
function rent(kobo: number | null, period: "month" | "year" | null) { return kobo === null ? "Rent not stated" : `${formatNaira(kobo)} per ${period ?? "period"}`; }

// Plain <img>: the Next optimiser would cache photos that must vanish when a listing loses eligibility.
function Photo({ src, alt, className }: { src: string; alt: string; className: string }) {
  // eslint-disable-next-line @next/next/no-img-element
  return <img src={src} alt={alt} className={className} />;
}

function Frame({ children }: { children: ReactNode }) {
  return (
    <main className="mx-auto min-h-svh max-w-3xl px-4 py-10 sm:px-10 sm:py-16">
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

export function ListingList() {
  const [items, setItems] = useState<Summary[] | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    read<{ items: Summary[] }>("/api/v1/listings", controller.signal).then(view => setItems(view.items)).catch(() => { if (!controller.signal.aborted) setFailed(true); });
    return () => controller.abort();
  }, []);
  return (
    <Frame>
      <h1 className="mt-8 text-3xl font-semibold tracking-tight">Rentals</h1>
      <p className="mt-3 text-stone-600">Each listing appears only while its owner checks, visit and availability are current. {DISCLAIMER}</p>
      {failed && <p role="alert" className="mt-6 text-sm text-red-900">Listings are unavailable right now. Please try again shortly.</p>}
      {!failed && items === null && <p role="status" className="mt-6">Loading listings…</p>}
      {items?.length === 0 && <p role="status" className="mt-6 rounded-lg bg-stone-50 p-4 text-sm leading-relaxed text-stone-600">No rentals are published yet. Listings appear here only after every check is complete.</p>}
      <ul className="mt-6 grid gap-4 sm:grid-cols-2">
        {items?.map(item => (
          <li key={item.id} className="overflow-hidden rounded-2xl border border-stone-200 bg-white shadow-sm">
            <Link href={`/listings/${item.id}`} className="block focus-visible:outline-2 focus-visible:outline-offset-4">
              {item.photo_id && <Photo src={`/api/v1/listings/${item.id}/photos/${item.photo_id}`} alt="" className="aspect-[4/3] w-full bg-stone-100 object-cover" />}
              <div className="space-y-1 p-4 text-sm">
                <p className="text-base font-semibold text-emerald-900">{[types[item.property_type], rooms(item.bedrooms)].filter(Boolean).join(" · ")} in {item.neighbourhood}</p>
                <p>{rent(item.rent_amount_kobo, item.rent_period)}</p>
                {item.total_mandatory_move_in_kobo !== null && <p className="text-stone-600">Move-in total {formatNaira(item.total_mandatory_move_in_kobo)}</p>}
              </div>
            </Link>
          </li>
        ))}
      </ul>
    </Frame>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return <div className="flex flex-wrap justify-between gap-2 border-b border-stone-100 py-2"><dt className="text-stone-600">{label}</dt><dd className="font-medium">{value}</dd></div>;
}

export function ListingDetail({ listingId }: { listingId: string }) {
  const [listing, setListing] = useState<Listing | null>(null);
  const [problem, setProblem] = useState("");
  useEffect(() => {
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
          <h1 className="text-3xl font-semibold tracking-tight">{[types[listing.property_type], rooms(listing.bedrooms)].filter(Boolean).join(" · ")} in {listing.neighbourhood}</h1>
          <p className="mt-2 text-lg">{rent(listing.rent_amount_kobo, listing.rent_period)}</p>
          <p className="mt-1 text-sm text-stone-600">The exact address is never shown on this page.</p>
        </header>
        {listing.photo_ids.length > 0 && <div className="grid gap-3 sm:grid-cols-2">{listing.photo_ids.map((photo, index) => <Photo key={photo} src={`/api/v1/listings/${listing.id}/photos/${photo}`} alt={`Photo ${index + 1} of ${listing.photo_ids.length}`} className="aspect-[4/3] w-full rounded-xl bg-stone-100 object-cover" />)}</div>}
        <section aria-labelledby="checks-heading" className="rounded-2xl bg-emerald-50 p-5 text-sm">
          <h2 id="checks-heading" className="text-lg font-semibold">Completed checks</h2>
          <ul className="mt-3 space-y-1">{listing.checks.map(check => <li key={check.category}>{checks[check.category]}: {month(check.checked_month)}</li>)}
            <li>Availability confirmed: {day(listing.availability_confirmed_on)}</li></ul>
          <p className="mt-3 text-stone-700">{DISCLAIMER}</p>
        </section>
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
