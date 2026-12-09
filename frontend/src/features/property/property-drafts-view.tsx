"use client";

// Decisions 212, 215, 217 and 220: "My houses" is a short list. One tap adds a house and opens the
// one-page listing form; its private name follows the details entered there.
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { AccountError, currentAccount, propertyMutation, propertyQuery } from "@/lib/auth-api";

type Summary = { id: string; label: string; state: "draft" | "archived"; version: number };
type DraftPage = { items: Summary[]; page: number; page_size: number; has_more: boolean };
type Listing = { state: "not_listed" | "listed" | "unlisted" | "removed"; published: boolean; reasons?: string[] };
// Decision 220: what renters have done about each house, from the owner's own lists.
type Activity = { messages: number; unread: number; viewings: number; waiting: number };
type Asks = { items: { property_id: string; role: string; state: string; unread: number }[] };
type Visits = { items: { property_id: string; role: string; state: string; needs_response: boolean }[] };
const ACTIVE_VIEWINGS = ["requested", "proposed", "confirmed"];

async function own<T>(path: string, signal?: AbortSignal): Promise<T | null> {
  const response = await fetch(path, { credentials: "same-origin", cache: "no-store", signal }).catch(() => null);
  return response?.ok ? (await response.json()) as T : null;
}

function activityOf(asks: Asks | null, visits: Visits | null): Record<string, Activity> {
  const result: Record<string, Activity> = {};
  const of = (id: string) => (result[id] ??= { messages: 0, unread: 0, viewings: 0, waiting: 0 });
  for (const item of asks?.items ?? []) if (item.role === "owner") { const entry = of(item.property_id); entry.messages += 1; entry.unread += item.unread; }
  for (const item of visits?.items ?? []) if (item.role === "owner" && ACTIVE_VIEWINGS.includes(item.state)) { const entry = of(item.property_id); entry.viewings += 1; if (item.needs_response) entry.waiting += 1; }
  return result;
}

function plural(count: number, word: string) { return `${count} ${word}${count === 1 ? "" : "s"}`; }

function HouseActivity({ activity, listing }: { activity?: Activity; listing?: Listing }) {
  const todo: string[] = [];
  if (activity?.unread) todo.push(`Reply to ${plural(activity.unread, "new message")}`);
  if (activity?.waiting) todo.push(`Answer ${plural(activity.waiting, "viewing request")}`);
  if (listing?.state === "listed" && !listing.published && listing.reasons?.includes("availability")) todo.push("Confirm it is still free (tap Edit)");
  if (!activity && todo.length === 0) return null;
  return <div className="mt-2 space-y-1">
    {activity && <p className="flex flex-wrap gap-x-4 gap-y-1">
      {activity.messages > 0 && <Link href="/account/enquiries" className="text-emerald-900 underline">{plural(activity.messages, "message")}{activity.unread ? ` (${activity.unread} new)` : ""}</Link>}
      {activity.viewings > 0 && <Link href="/account/viewings" className="text-emerald-900 underline">{plural(activity.viewings, "viewing")}</Link>}
    </p>}
    {todo.length > 0 && <p className="rounded-lg bg-amber-50 px-2 py-1 text-amber-950"><span className="font-semibold">To do: </span>{todo.join(" · ")}</p>}
  </div>;
}

function HouseState({ house, listing }: { house: Summary; listing?: Listing }) {
  if (house.state !== "draft") return <p className="mt-0.5 text-stone-600">Removed</p>;
  if (!listing) return <p className="mt-0.5 text-stone-600">Not listed yet</p>;
  const [text, colour] = listing.published ? ["Live: renters can see it", "bg-emerald-50 text-emerald-900"]
    : listing.state === "listed" ? ["Hidden for now: tap Edit to see why", "bg-amber-50 text-amber-950"]
    : listing.state === "removed" ? ["Taken down by DWELLGROUND", "bg-red-50 text-red-900"]
    : ["Not listed yet", "bg-stone-100 text-stone-700"];
  return <p className={`mt-1 inline-block rounded-full px-2 py-0.5 text-xs font-medium ${colour}`}>{text}</p>;
}

export function PropertyDraftsView() {
  const router = useRouter();
  const [list, setList] = useState<DraftPage | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(true);
  // Decision 217: each house says whether renters can see it.
  const [listings, setListings] = useState<Record<string, Listing>>({});
  const [activity, setActivity] = useState<Record<string, Activity>>({});
  const generation = useRef(0);
  const requestId = useRef<string | null>(null);
  const clearPrivate = useCallback(() => { generation.current++; setList(null); requestId.current = null; }, []);

  const reload = useCallback(async (page = 1, signal?: AbortSignal) => {
    const current = generation.current;
    setBusy(true);
    try {
      await currentAccount(signal);
      const data = await propertyQuery<DraftPage>(`?page=${page}&page_size=20`, signal);
      if (signal?.aborted || current !== generation.current) return;
      setList(data); setError("");
      const found = await Promise.all(data.items.filter((house) => house.state === "draft").map(async (house) => {
        try { return [house.id, await propertyQuery<Listing>(`/${encodeURIComponent(house.id)}/listing`, signal)] as const; } catch { return null; }
      }));
      const [asks, visits] = await Promise.all([own<Asks>("/api/v1/auth/enquiries", signal), own<Visits>("/api/v1/auth/viewings", signal)]);
      if (signal?.aborted || current !== generation.current) return;
      setListings(Object.fromEntries(found.filter((entry) => entry !== null)));
      setActivity(activityOf(asks, visits));
    } catch (failure) {
      if (signal?.aborted || current !== generation.current) return;
      clearPrivate();
      if (failure instanceof AccountError && failure.status === 401) window.location.replace("/login");
      setError(failure instanceof Error ? failure.message : "Unable to load your houses. Reload to try again.");
    } finally { if (!signal?.aborted) setBusy(false); }
  }, [clearPrivate]);

  useEffect(() => {
    const controller = new AbortController();
    const load = () => { void reload(1, controller.signal); };
    load();
    window.addEventListener("focus", load);
    window.addEventListener("pageshow", load);
    window.addEventListener("pagehide", clearPrivate);
    return () => { controller.abort(); window.removeEventListener("focus", load); window.removeEventListener("pageshow", load); window.removeEventListener("pagehide", clearPrivate); };
  }, [clearPrivate, reload]);

  async function add() {
    setBusy(true); setError(""); setNotice("");
    try {
      if (!requestId.current) requestId.current = crypto.randomUUID();
      const created = await propertyMutation<Summary>("", { request_id: requestId.current, label: "My house" });
      requestId.current = null;
      router.push(`/landlord/properties/${encodeURIComponent(created.id)}/list`);
    } catch (failure) {
      if (failure instanceof AccountError && [401, 403].includes(failure.status)) clearPrivate();
      setError(failure instanceof Error ? failure.message : "Unable to add the house. Try again.");
      setBusy(false);
    }
  }

  async function remove(house: Summary) {
    setBusy(true); setError(""); setNotice("");
    try {
      await propertyMutation(`/${encodeURIComponent(house.id)}/archive`, { expected_version: house.version });
      setNotice(`"${house.label}" was removed from your list of active houses.`);
      await reload();
    } catch (failure) {
      if (failure instanceof AccountError && [401, 403].includes(failure.status)) clearPrivate();
      setError(failure instanceof Error ? failure.message : "Unable to remove this house. Reload and try again.");
      setBusy(false);
    }
  }

  return <>
    <header className="rounded-xl bg-gradient-to-br from-orange-800 via-orange-700 to-amber-700 px-4 py-3 text-white">
      <h1 className="text-2xl font-semibold">My houses</h1>
      <p className="mt-1 text-sm text-orange-50">Add a house and fill in one short form to list it.</p>
    </header>
    {error && <p role="alert" className="mt-4 text-sm text-red-900">{error}</p>}
    {notice && <p role="status" className="mt-4 text-sm text-emerald-900">{notice}</p>}
    {!list ? <div className="mt-6"><p role="status">{busy ? "Loading your houses…" : "Your houses are unavailable."}</p>{!busy && <Link href="/account/landlord" className="mt-4 block text-sm text-emerald-900 underline">Landlord setup</Link>}</div> : <>
      <button type="button" disabled={busy} onClick={() => void add()} className="mt-4 w-full rounded-xl bg-orange-700 px-5 py-3.5 text-base font-semibold text-white hover:bg-orange-800 disabled:opacity-60">{busy ? "Please wait…" : list.items.length === 0 ? "Start listing my house" : "Add another house"}</button>
      {list.items.length > 0 && <ul aria-label="My houses" className="mt-4 space-y-2">{list.items.map((house) => <li key={house.id} className="rounded-xl border border-stone-200 bg-white p-3 text-sm">
        <p className="break-words font-semibold">{house.label}</p>
        <HouseState house={house} listing={listings[house.id]} />
        {house.state === "draft" && <HouseActivity activity={activity[house.id]} listing={listings[house.id]} />}
        {house.state === "draft" && <div className="mt-2 flex flex-wrap items-center gap-3">
          <Link href={`/landlord/properties/${encodeURIComponent(house.id)}/list`} className="rounded-lg bg-orange-700 px-3 py-2 font-medium text-white hover:bg-orange-800">{listings[house.id]?.state === "listed" ? "Edit" : "Finish listing"}</Link>
          {listings[house.id]?.published && <Link href={`/listings/${encodeURIComponent(house.id)}`} className="text-emerald-900 underline">See it as renters do</Link>}
          <button type="button" disabled={busy} onClick={() => void remove(house)} className="text-red-900 underline disabled:opacity-50">Remove this house</button>
        </div>}
      </li>)}</ul>}
      {(list.page > 1 || list.has_more) && <div className="mt-3 flex gap-4 text-sm"><button disabled={busy || list.page <= 1} onClick={() => void reload(list.page - 1)} className="underline disabled:opacity-40">Previous</button><button disabled={busy || !list.has_more} onClick={() => void reload(list.page + 1)} className="underline disabled:opacity-40">More houses</button></div>}
    </>}
    <Link href="/account" className="mt-6 inline-block text-sm text-emerald-900 underline">Back to account</Link>
  </>;
}
