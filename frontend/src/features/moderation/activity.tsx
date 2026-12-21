"use client";

// Decision 225: each contact a renter made and how far it went. Only the house, dates and
// yes/no stages come from the API; message text, names and contact details never do.
import Link from "next/link";
import { useEffect, useState } from "react";
import { types } from "@/features/listing/public-listings";

type Rental = "not_reported" | "tenant_reported" | "owner_reported" | "confirmed_by_both" | "reviewed_confirmed" | "reviewed_not_confirmed";
type Viewing = "none" | "asked" | "booked" | "done" | "did_not_happen";
type Item = { enquiry_id: string; property_id: string; area: string | null; property_type: string | null; bedrooms: number | null; contacted_at: string; owner_replied: boolean; viewing: Viewing; rental: Rental };
type Totals = { contacts: number; owner_replied: number; viewings_booked: number; rentals_agreed: number };

const VIEWING: Record<Viewing, string> = { none: "No", asked: "Asked for", booked: "Booked", done: "Done", did_not_happen: "Did not happen" };
const RENTAL: Record<Rental, string> = {
  not_reported: "Not said yet",
  tenant_reported: "Yes, the renter said so",
  owner_reported: "Yes, the owner said so",
  confirmed_by_both: "Yes, both said so",
  reviewed_confirmed: "Yes, confirmed by staff",
  reviewed_not_confirmed: "Staff could not confirm it",
};

function when(value: string) {
  return new Date(value).toLocaleString("en-NG", { timeZone: "Africa/Lagos", day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit" });
}

function house(item: Item) {
  const kind = item.property_type ? types[item.property_type as keyof typeof types] ?? "House" : "House";
  const rooms = item.bedrooms ? ` · ${item.bedrooms} bedroom${item.bedrooms === 1 ? "" : "s"}` : "";
  return `${item.area ?? "Area not set"} · ${kind}${rooms}`;
}

export function ActivityView() {
  const [view, setView] = useState<{ items: Item[]; totals: Totals } | null>(null);
  const [problem, setProblem] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    fetch("/api/v1/auth/moderation/activity", { credentials: "same-origin", cache: "no-store", signal: controller.signal })
      .then(response => {
        if (response.status === 401) throw new Error("Sign in to continue.");
        if (response.status === 403) throw new Error("You do not have access to this page.");
        if (!response.ok) throw new Error("This is unavailable right now. Please try again shortly.");
        return response.json() as Promise<{ items: Item[]; totals: Totals }>;
      })
      .then(setView)
      .catch((failure: Error) => { if (!controller.signal.aborted) setProblem(failure.message); });
    return () => controller.abort();
  }, []);
  if (problem) return <p role="alert" className="mt-4 text-sm text-red-900">{problem}</p>;
  if (!view) return <p className="mt-4 text-sm text-stone-600">Loading…</p>;
  const totals: [string, number][] = [["Renters made contact", view.totals.contacts], ["Owners replied", view.totals.owner_replied], ["Viewings booked", view.totals.viewings_booked], ["Rentals agreed", view.totals.rentals_agreed]];
  return (
    <section aria-labelledby="activity-heading" className="mt-6 text-sm">
      <h2 id="activity-heading" className="font-semibold">Renter activity</h2>
      <p className="mt-1 text-stone-600">Each time a renter contacted an owner, and how far it went. Messages, names and phone numbers stay private.</p>
      <dl className="mt-4 grid grid-cols-2 gap-3">{totals.map(([label, value]) => <div key={label} className="rounded-lg bg-stone-100 p-3"><dt className="text-stone-600">{label}</dt><dd className="text-xl font-semibold">{value}</dd></div>)}</dl>
      {view.items.length === 0 && <p className="mt-6 text-stone-600">No renter has contacted an owner yet.</p>}
      {view.items.length > 0 && <p className="mt-4 text-stone-600">Newest first{view.items.length === 200 ? ", latest 200" : ""}.</p>}
      {view.items.map(item => <article key={item.enquiry_id} className="mt-3 rounded-lg border border-stone-200 p-4">
        <p className="font-medium"><Link href={`/listings/${item.property_id}`} className="text-emerald-900 underline">{house(item)}</Link></p>
        <p className="mt-1 text-stone-600">Contacted {when(item.contacted_at)}</p>
        <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
          <dt className="text-stone-600">Owner replied</dt><dd>{item.owner_replied ? "Yes" : "No"}</dd>
          <dt className="text-stone-600">Viewing</dt><dd>{VIEWING[item.viewing]}</dd>
          <dt className="text-stone-600">Rental agreed</dt><dd>{RENTAL[item.rental]}</dd>
        </dl>
      </article>)}
    </section>
  );
}
