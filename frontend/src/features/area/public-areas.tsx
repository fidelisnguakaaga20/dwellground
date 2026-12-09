"use client";

import Link from "next/link";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { wholeNaira } from "@/features/listing/public-listings";
import { categories, corroborations, disputes, formatDate, methods, scopes, sources, type Category, type Method, type Scope, type Source } from "./labels";

type Coverage = { category: Category; status: "present" | "outdated" | "not_assessed"; observation_count: number; source_types: Source[] };
type Area = { id: string; label: string; coverage: Coverage[] };
type Note = { id: string; place: string; category: Category; body: string; source_type: Source; method: Method; scope: Scope; observed_on: string; reviewed_on: string; review_due_on: string; freshness: "current" | "outdated"; corroboration: keyof typeof corroborations; dispute_state: keyof typeof disputes; corrected: boolean };
export type Guide = Area & { observations: Note[]; page: number; has_more: boolean };
const statusLabels = { present: "Reviewed", outdated: "Outdated", not_assessed: "Not assessed" };

function Frame({ children }: { children: ReactNode }) {
  return (
    <main className="mx-auto min-h-svh max-w-3xl px-4 py-6 sm:px-10 sm:py-16">
      <Link href="/" className="text-sm font-semibold tracking-[0.15em] text-emerald-900 focus-visible:outline-2 focus-visible:outline-offset-4">DWELLGROUND</Link>
      {children}
    </main>
  );
}

// Decision 222: only checked categories get a row; the unchecked ones share one line,
// so the page is not a wall of "Not assessed" while no area notes exist yet.
function CoverageList({ items }: { items: Coverage[] }) {
  const checked = items.filter(item => item.status !== "not_assessed");
  const waiting = items.filter(item => item.status === "not_assessed").map(item => categories[item.category]);
  return (
    <ul className="mt-3 space-y-2 text-sm">
      {checked.map(item => (
        <li key={item.category} className="flex flex-wrap justify-between gap-2 rounded-lg bg-stone-50 px-3 py-2">
          <span>{categories[item.category]}</span>
          <span className={item.status === "present" ? "font-medium text-emerald-900" : "font-medium text-stone-600"}>{statusLabels[item.status]}{item.observation_count > 0 ? ` · ${item.observation_count} ${item.observation_count === 1 ? "note" : "notes"} · ${item.source_types.map(source => sources[source]).join(", ")}` : ""}</span>
        </li>
      ))}
      {waiting.length > 0 && <li className="rounded-lg bg-stone-50 px-3 py-2 text-stone-600">Not assessed yet: {waiting.join(", ")}.</li>}
    </ul>
  );
}

type Rentals = { area_id: string; houses: number; lowest_annual_rent_kobo: number | null; water_present: number; electricity_present: number;
  road_answered: number; road_tarred: number; water_source_answered: number; borehole: number; flooding_answered: number; flooding_seen: number };

function useRentals() {
  const [rentals, setRentals] = useState<Map<string, Rentals> | "failed" | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    read<{ items: Rentals[] }>("/api/v1/listings/areas", controller.signal)
      .then(view => setRentals(new Map(view.items.map(item => [item.area_id, item]))))
      .catch(() => { if (!controller.signal.aborted) setRentals("failed"); });
    return () => controller.abort();
  }, []);
  return rentals;
}

const of = (count: number, houses: number) => `${count} of ${houses} ${houses === 1 ? "house" : "houses"}`;
const answered = (count: number, owners: number) => `${count} of ${owners} ${owners === 1 ? "owner" : "owners"} who answered`;

// Decision 222: each area leads with its houses for rent and what their owners say.
function AreaRentals({ label, areaId, rentals }: { label: string; areaId: string; rentals: Map<string, Rentals> | "failed" | null }) {
  if (rentals === null) return <p role="status" className="mt-3 text-sm text-stone-600">Counting houses…</p>;
  if (rentals === "failed") return <Link href={`/listings?area=${encodeURIComponent(areaId)}`} className="mt-3 inline-block text-sm font-medium text-emerald-900 underline underline-offset-4">See houses for rent in {label}</Link>;
  const item = rentals.get(areaId);
  if (!item || item.houses === 0) return (
    <div className="mt-3 text-sm">
      <p className="text-stone-600">No houses for rent here yet.</p>
      <Link href="/register?for=landlord" className="mt-1 inline-block font-medium text-emerald-900 underline underline-offset-4">Own a house here? List it free</Link>
    </div>
  );
  const houses = item.houses === 1 ? "1 house" : `${item.houses} houses`;
  return (
    <div className="mt-3">
      <p className="font-medium">{houses} for rent{item.lowest_annual_rent_kobo !== null ? ` · from ${wholeNaira(item.lowest_annual_rent_kobo)} a year` : ""}</p>
      <p className="mt-2 text-sm font-medium text-stone-700">What owners say</p>
      <ul className="mt-1 text-sm text-stone-700">
        <li><span aria-hidden="true">💧 </span>Water supply: {of(item.water_present, item.houses)}</li>
        <li><span aria-hidden="true">⚡ </span>Electricity: {of(item.electricity_present, item.houses)}</li>
        {/* SRS-A-004 street answers: out of the owners who answered, not all houses. */}
        {item.road_answered > 0 && <li><span aria-hidden="true">🛣️ </span>Tarred road: {answered(item.road_tarred, item.road_answered)}</li>}
        {item.water_source_answered > 0 && <li><span aria-hidden="true">🚰 </span>Borehole: {answered(item.borehole, item.water_source_answered)}</li>}
        {item.flooding_answered > 0 && <li><span aria-hidden="true">🌧️ </span>Water collects on the street in rain: {answered(item.flooding_seen, item.flooding_answered)}</li>}
      </ul>
      <Link href={`/listings?area=${encodeURIComponent(areaId)}`} className="mt-3 inline-block rounded-lg bg-emerald-900 px-4 py-2.5 text-sm font-medium text-white focus-visible:outline-2 focus-visible:outline-offset-4">See the {houses} in {label}</Link>
    </div>
  );
}

function checkedNotes(items: Coverage[]) {
  return items.filter(item => item.status !== "not_assessed").reduce((total, item) => total + item.observation_count, 0);
}

async function read<T>(url: string, signal: AbortSignal): Promise<T> {
  const response = await fetch(url, { cache: "no-store", credentials: "omit", signal });
  if (!response.ok) throw new Error(String(response.status));
  return response.json() as Promise<T>;
}

export function AreaList() {
  const [areas, setAreas] = useState<Area[] | null>(null);
  const [failed, setFailed] = useState(false);
  const rentals = useRentals();
  useEffect(() => {
    const controller = new AbortController();
    read<{ items: Area[] }>("/api/v1/areas", controller.signal).then(view => setAreas(view.items)).catch(() => { if (!controller.signal.aborted) setFailed(true); });
    return () => controller.abort();
  }, []);
  return (
    <Frame>
      <h1 className="mt-4 text-3xl font-semibold tracking-tight">Explore areas</h1>
      <p className="mt-2 text-stone-600">Houses for rent in each area, and what their owners say. DWELLGROUND has not checked what owners say.</p>
      {failed && <p role="alert" className="mt-6 text-sm text-red-900">Areas are unavailable right now. Please try again shortly.</p>}
      {!failed && areas === null && <p role="status" className="mt-6">Loading areas…</p>}
      {areas?.length === 0 && <p role="status" className="mt-6 rounded-lg bg-stone-50 p-4 text-sm leading-relaxed text-stone-600">No area guides are available yet. Guides appear here only for approved areas, after review.</p>}
      {areas?.map(area => {
        const notes = checkedNotes(area.coverage);
        return (
          <section key={area.id} aria-labelledby={`area-${area.id}`} className="mt-4 rounded-2xl border border-stone-200 bg-white p-4 shadow-sm">
            <h2 id={`area-${area.id}`} className="text-xl font-semibold"><Link href={`/areas/${area.id}`} className="text-emerald-900 underline underline-offset-4">{area.label}</Link></h2>
            <AreaRentals label={area.label} areaId={area.id} rentals={rentals} />
            <p className="mt-3 border-t border-stone-100 pt-2 text-sm text-stone-600">{notes > 0
              ? <Link href={`/areas/${area.id}`} className="font-medium text-emerald-900 underline underline-offset-4">Read {notes} checked area {notes === 1 ? "note" : "notes"}</Link>
              : "Checked area notes: coming soon."}</p>
          </section>
        );
      })}
    </Frame>
  );
}

export function AreaGuide({ areaId, initial = null }: { areaId: string; initial?: Guide | null }) {
  const [guide, setGuide] = useState<Guide | null>(initial);
  const [problem, setProblem] = useState("");
  const [page, setPage] = useState(1);
  // Page 1 already read by the server (decision 182): skip that browser read once.
  const served = useRef(initial !== null);
  useEffect(() => {
    if (served.current) { served.current = false; return; }
    const controller = new AbortController();
    read<Guide>(`/api/v1/areas/${encodeURIComponent(areaId)}?page=${page}`, controller.signal).then(setGuide).catch((failure: Error) => {
      if (!controller.signal.aborted) setProblem(failure.message === "404" ? "This area guide is not available." : "Area guides are unavailable right now. Please try again shortly.");
    });
    return () => controller.abort();
  }, [areaId, page]);
  const rentals = useRentals();
  return (
    <Frame>
      <Link href="/areas" className="mt-4 block w-fit text-sm text-emerald-900 underline underline-offset-4">All areas</Link>
      {problem && <p role="alert" className="mt-6 text-sm text-red-900">{problem}</p>}
      {!problem && !guide && <p role="status" className="mt-6">Loading area guide…</p>}
      {guide && <>
        <h1 className="mt-4 text-3xl font-semibold tracking-tight">{guide.label}</h1>
        <section aria-label={`Houses for rent in ${guide.label}`} className="mt-4 rounded-2xl border border-stone-200 bg-white p-4 shadow-sm">
          <AreaRentals label={guide.label} areaId={areaId} rentals={rentals} />
          <p className="mt-2 text-xs text-stone-600">DWELLGROUND has not checked what owners say.</p>
        </section>
        <h2 className="mt-8 text-lg font-semibold">Checked area notes</h2>
        <p className="mt-2 text-sm leading-relaxed text-stone-600">Each note records what was observed on its date, not conditions at other times or seasons. No report of flooding does not mean flood-free, and no recorded incident does not mean guaranteed safety.</p>
        <CoverageList items={guide.coverage} />
        {guide.observations.length === 0 && <p role="status" className="mt-3 rounded-lg bg-stone-50 p-4 text-sm text-stone-600">No reviewed notes are available for this area yet. Checked area notes are coming soon.</p>}
        {guide.observations.map(note => (
          <article key={note.id} className="mt-4 rounded-2xl border border-stone-200 bg-white p-5 shadow-sm">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="font-semibold">{categories[note.category]}</h3>
              {note.freshness === "outdated" && <span className="rounded-full bg-amber-100 px-3 py-1 text-xs font-semibold text-amber-950">Outdated: review was due {formatDate(note.review_due_on)}</span>}
              {note.dispute_state !== "undisputed" && <span className="rounded-full bg-amber-100 px-3 py-1 text-xs font-semibold text-amber-950">{disputes[note.dispute_state]}</span>}
              {note.corrected && <span className="rounded-full bg-stone-100 px-3 py-1 text-xs font-semibold text-stone-700">Corrected note</span>}
            </div>
            <p className="mt-3 break-words leading-relaxed">{note.body}</p>
            <dl className="mt-4 grid gap-x-6 gap-y-1 text-sm text-stone-600 sm:grid-cols-2">
              <div><dt className="inline">Place: </dt><dd className="inline">{note.place}</dd></div>
              <div><dt className="inline">Scope: </dt><dd className="inline">{scopes[note.scope]}</dd></div>
              <div><dt className="inline">Source: </dt><dd className="inline">{sources[note.source_type]}</dd></div>
              <div><dt className="inline">Method: </dt><dd className="inline">{methods[note.method]}</dd></div>
              <div><dt className="inline">Observed: </dt><dd className="inline">{formatDate(note.observed_on)}</dd></div>
              <div><dt className="inline">Reviewed: </dt><dd className="inline">{formatDate(note.reviewed_on)}</dd></div>
              <div><dt className="inline">Corroboration: </dt><dd className="inline">{corroborations[note.corroboration]}</dd></div>
              <div><dt className="inline">Dispute state: </dt><dd className="inline">{disputes[note.dispute_state]}</dd></div>
            </dl>
            <Link href={`/account/area-corrections?note=${note.id}`} className="mt-3 inline-block text-sm text-emerald-900 underline underline-offset-4">Request a correction</Link>
          </article>
        ))}
        <div className="mt-6 flex gap-4 text-sm">
          {guide.page > 1 && <button onClick={() => setPage(guide.page - 1)} className="underline">Previous notes</button>}
          {guide.has_more && <button onClick={() => setPage(guide.page + 1)} className="underline">More notes</button>}
        </div>
      </>}
    </Frame>
  );
}
