"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { changeSaved, ListingCard, type Summary } from "./public-listings";

type Item = { property_id: string; saved_at: string; listing: Summary | null };

function day(value: string) { return new Date(value).toLocaleDateString("en-NG", { day: "numeric", month: "short", year: "numeric" }); }

export function SavedListings() {
  const [items, setItems] = useState<Item[] | null>(null);
  const [limit, setLimit] = useState(200);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    fetch("/api/v1/listings/saved", { credentials: "same-origin", cache: "no-store", signal: controller.signal }).then(async response => {
      if (response.status === 401) throw new Error("Sign in as a tenant to see saved rentals.");
      if (response.status === 403) throw new Error("Only tenant accounts can save rentals.");
      if (!response.ok) throw new Error("Saved rentals are unavailable right now. Please try again shortly.");
      const view = await response.json() as { items: Item[]; limit: number };
      setItems(view.items); setLimit(view.limit);
    }).catch((failure: Error) => { if (!controller.signal.aborted) setProblem(failure.message); });
    return () => controller.abort();
  }, []);
  async function remove(id: string) {
    setBusy(id); setProblem("");
    try {
      await changeSaved(id, false);
      setItems(current => current?.filter(item => item.property_id !== id) ?? null);
    } catch (failure) {
      setProblem(failure instanceof Error ? failure.message : "Please try again shortly.");
    } finally { setBusy(""); }
  }
  return (
    <>
      <h1 className="text-2xl font-semibold tracking-tight">Saved rentals</h1>
      <p className="mt-3 text-sm leading-relaxed text-stone-600">Only you can see this list. A saved rental shows its details only while it is still published. You can save up to {limit}.</p>
      {problem && <p role="alert" className="mt-6 text-sm text-red-900">{problem}</p>}
      {!problem && items === null && <p role="status" className="mt-6">Loading saved rentals…</p>}
      {items?.length === 0 && <p role="status" className="mt-6 rounded-lg bg-stone-50 p-4 text-sm text-stone-600">You have not saved any rentals. <Link href="/listings" className="text-emerald-900 underline underline-offset-4">Browse rentals</Link></p>}
      <ul className="mt-6 space-y-4">
        {items?.map(item => (
          <li key={item.property_id} className="overflow-hidden rounded-2xl border border-stone-200 bg-white">
            {item.listing ? <ListingCard item={item.listing} /> : <p className="p-4 text-sm text-stone-600">This rental is no longer available.</p>}
            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-stone-100 px-4 py-2 text-sm">
              <span className="text-stone-600">Saved {day(item.saved_at)}</span>
              <button type="button" onClick={() => remove(item.property_id)} disabled={busy === item.property_id} className="text-emerald-900 underline underline-offset-4 disabled:opacity-60">Remove</button>
            </div>
          </li>
        ))}
      </ul>
    </>
  );
}
