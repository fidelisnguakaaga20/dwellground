"use client";

import Link from "next/link";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { categories, corroborations, disputes, formatDate, methods, scopes, sources, type Category, type Method, type Scope, type Source } from "./labels";

type Coverage = { category: Category; status: "present" | "outdated" | "not_assessed"; observation_count: number; source_types: Source[] };
type Area = { id: string; label: string; coverage: Coverage[] };
type Note = { id: string; place: string; category: Category; body: string; source_type: Source; method: Method; scope: Scope; observed_on: string; reviewed_on: string; review_due_on: string; freshness: "current" | "outdated"; corroboration: keyof typeof corroborations; dispute_state: keyof typeof disputes; corrected: boolean };
export type Guide = Area & { observations: Note[]; page: number; has_more: boolean };
const statusLabels = { present: "Reviewed", outdated: "Outdated", not_assessed: "Not assessed" };

function Frame({ children }: { children: ReactNode }) {
  return (
    <main className="mx-auto min-h-svh max-w-3xl px-4 py-10 sm:px-10 sm:py-16">
      <Link href="/" className="text-sm font-semibold tracking-[0.15em] text-emerald-900 focus-visible:outline-2 focus-visible:outline-offset-4">DWELLGROUND</Link>
      {children}
    </main>
  );
}

function CoverageList({ items }: { items: Coverage[] }) {
  return (
    <ul className="mt-4 space-y-2 text-sm">
      {items.map(item => (
        <li key={item.category} className="flex flex-wrap justify-between gap-2 rounded-lg bg-stone-50 px-3 py-2">
          <span>{categories[item.category]}</span>
          <span className={item.status === "present" ? "font-medium text-emerald-900" : "font-medium text-stone-600"}>{statusLabels[item.status]}{item.observation_count > 0 ? ` · ${item.observation_count} ${item.observation_count === 1 ? "note" : "notes"} · ${item.source_types.map(source => sources[source]).join(", ")}` : ""}</span>
        </li>
      ))}
    </ul>
  );
}

async function read<T>(url: string, signal: AbortSignal): Promise<T> {
  const response = await fetch(url, { cache: "no-store", credentials: "omit", signal });
  if (!response.ok) throw new Error(String(response.status));
  return response.json() as Promise<T>;
}

export function AreaList() {
  const [areas, setAreas] = useState<Area[] | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    read<{ items: Area[] }>("/api/v1/areas", controller.signal).then(view => setAreas(view.items)).catch(() => { if (!controller.signal.aborted) setFailed(true); });
    return () => controller.abort();
  }, []);
  return (
    <Frame>
      <h1 className="mt-8 text-3xl font-semibold tracking-tight">Explore areas</h1>
      <p className="mt-3 text-stone-600">Reviewed written notes about supported neighborhoods. Coverage is not a safety or quality score.</p>
      {failed && <p role="alert" className="mt-6 text-sm text-red-900">Area guides are unavailable right now. Please try again shortly.</p>}
      {!failed && areas === null && <p role="status" className="mt-6">Loading areas…</p>}
      {areas?.length === 0 && <p role="status" className="mt-6 rounded-lg bg-stone-50 p-4 text-sm leading-relaxed text-stone-600">No area guides are available yet. Guides appear here only for approved areas, after review.</p>}
      {areas?.map(area => (
        <section key={area.id} className="mt-6 rounded-2xl border border-stone-200 bg-white p-6 shadow-sm">
          <h2 className="text-xl font-semibold"><Link href={`/areas/${area.id}`} className="text-emerald-900 underline underline-offset-4">{area.label}</Link></h2>
          <CoverageList items={area.coverage} />
        </section>
      ))}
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
  return (
    <Frame>
      <Link href="/areas" className="mt-8 block text-sm text-emerald-900 underline underline-offset-4">All areas</Link>
      {problem && <p role="alert" className="mt-6 text-sm text-red-900">{problem}</p>}
      {!problem && !guide && <p role="status" className="mt-6">Loading area guide…</p>}
      {guide && <>
        <h1 className="mt-4 text-3xl font-semibold tracking-tight">{guide.label}</h1>
        <p className="mt-3 text-sm leading-relaxed text-stone-600">Each note records what was observed on its date, not conditions at other times or seasons. No report of flooding does not mean flood-free, and no recorded incident does not mean guaranteed safety.</p>
        <h2 className="mt-8 text-lg font-semibold">Information coverage</h2>
        <CoverageList items={guide.coverage} />
        <h2 className="mt-8 text-lg font-semibold">Reviewed notes</h2>
        {guide.observations.length === 0 && <p role="status" className="mt-3 rounded-lg bg-stone-50 p-4 text-sm text-stone-600">No reviewed notes are available for this area yet.</p>}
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
