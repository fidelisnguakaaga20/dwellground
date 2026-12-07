"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { AccountError, propertyMutation, propertyQuery } from "@/lib/auth-api";

type State = "available" | "pending" | "rented" | "withdrawn";
type Availability = {
  property_version: number; offer_version: number | null; version: number;
  state: State | "unknown"; effective_state: State | "unknown"; fresh: boolean;
  reason: "not_confirmed" | "current" | "expired" | "changed" | "archived" | "not_available";
  declared_at: string | null; expires_at: string | null; server_time: string; can_update: boolean;
};
const labels = { unknown: "Unknown", available: "Available", pending: "Pending", rented: "Rented", withdrawn: "Withdrawn" };
function date(value: string) { return new Date(value).toLocaleString("en-NG", { timeZoneName: "short" }); }

export function RentalAvailabilityView({ propertyId, embedded = false }: { propertyId: string; embedded?: boolean }) {
  const [data, setData] = useState<Availability | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(true);
  const [deadlinePassed, setDeadlinePassed] = useState(false);
  const generation = useRef(0);
  const path = `/${encodeURIComponent(propertyId)}/availability`;
  const invalidate = useCallback(() => { generation.current++; }, []);
  const clear = useCallback(() => { invalidate(); setData(null); setNotice(""); setDeadlinePassed(false); }, [invalidate]);

  const load = useCallback(async (signal?: AbortSignal) => {
    const current = ++generation.current;
    setBusy(true); setNotice("");
    try {
      const result = await propertyQuery<Availability>(path, signal);
      if (signal?.aborted || current !== generation.current) return;
      setData(result); setDeadlinePassed(false); setError("");
    } catch (failure) {
      if (signal?.aborted || current !== generation.current) return;
      setData(null);
      if (failure instanceof AccountError && failure.status === 401) window.location.replace("/login");
      setError(failure instanceof Error ? failure.message : "Unable to load availability. Reload to try again.");
    } finally { if (!signal?.aborted && current === generation.current) setBusy(false); }
  }, [path]);

  useEffect(() => {
    const controller = new AbortController();
    const refresh = () => { void load(controller.signal); };
    refresh();
    window.addEventListener("focus", refresh); window.addEventListener("pageshow", refresh); window.addEventListener("pagehide", clear);
    return () => { controller.abort(); invalidate(); window.removeEventListener("focus", refresh); window.removeEventListener("pageshow", refresh); window.removeEventListener("pagehide", clear); };
  }, [clear, invalidate, load]);

  useEffect(() => {
    if (!data?.fresh || !data.expires_at) return;
    // Server-relative duration avoids treating a phone's incorrect wall clock as authority.
    const remaining = Math.max(0, Date.parse(data.expires_at) - Date.parse(data.server_time));
    const timer = window.setTimeout(() => { setDeadlinePassed(true); void load(); }, Math.min(remaining, 2_147_483_647));
    return () => window.clearTimeout(timer);
  }, [data, load]);

  async function save(state: State) {
    if (!data || busy || !data.can_update) return;
    const current = ++generation.current;
    setBusy(true); setError(""); setNotice("");
    try {
      const result = await propertyMutation<Availability>(path, { state, expected_version: data.version, expected_property_version: data.property_version, expected_offer_version: data.offer_version });
      if (current !== generation.current) return;
      setData(result); setDeadlinePassed(false); setNotice("Private availability saved.");
    } catch (failure) {
      if (current !== generation.current) return;
      // A failed/uncertain write must not leave an old success status or enable stale retries.
      setData(null);
      setError(failure instanceof Error ? failure.message : "Unable to save. Reload to check whether the change was saved.");
    } finally { if (current === generation.current) setBusy(false); }
  }

  const status = deadlinePassed ? "unknown" : data?.effective_state;
  return <>
    {!embedded && <><h1 className="text-2xl font-semibold">Rental availability</h1>
    <p className="mt-4 text-sm leading-relaxed">Record whether this unit is still available. This is your private declaration. It does not verify the property, approve a listing or publish it.</p></>}
    {error && <p role="alert" className="mt-4 text-sm text-red-900">{error}</p>}
    {notice && <p role="status" className="mt-4 text-sm text-emerald-900">{notice}</p>}
    <button disabled={busy} onClick={() => void load()} className="mt-5 text-sm text-emerald-900 underline disabled:opacity-50">Reload availability</button>
    {!data ? <p role="status" className="mt-5">{busy ? "Loading availability…" : "Availability unavailable. Reload before trying again."}</p> : <>
      <section aria-label="Saved availability" className="mt-6 space-y-4 rounded-lg bg-stone-50 p-4 text-sm">
        <p>Current status: <strong data-testid="availability-status">{status ? labels[status] : "Unknown"}</strong></p>
        {data.reason === "not_confirmed" && <p>Availability has not been confirmed.</p>}
        {(data.reason === "expired" || deadlinePassed) && <p>The available declaration has expired. Confirm again if the unit is still available.</p>}
        {data.reason === "changed" && <p>The property or rental terms changed. Check the saved details, then confirm availability again.</p>}
        {data.reason === "archived" && <p>This property is archived. Availability is withdrawn and cannot be changed.</p>}
        {data.reason === "not_available" && <p>This unit is not currently declared available.</p>}
        {data.declared_at && <p>Last declaration: {labels[data.state]} · <time dateTime={data.declared_at}>{date(data.declared_at)}</time></p>}
        {data.expires_at && <p>Confirmation deadline: <time dateTime={data.expires_at}>{date(data.expires_at)}</time></p>}
      </section>
      {!data.can_update && data.reason !== "archived" && <p className="mt-5 text-sm">Save rental terms before recording availability.</p>}
      {data.can_update && <fieldset disabled={busy} className="mt-6 space-y-4" aria-busy={busy}>
        <legend className="mb-3 font-semibold">Update availability</legend>
        <p className="text-sm">Available confirmations last seven days by default. Editing the property or rental terms requires a new confirmation. Mark rented or withdrawn as soon as that changes.</p>
        <div className="flex flex-col gap-3 sm:flex-row sm:flex-wrap">
          <button onClick={() => void save("available")} className="rounded-lg bg-emerald-900 px-4 py-3 text-sm text-white disabled:opacity-50">Confirm still available</button>
          <button onClick={() => void save("pending")} className="rounded-lg border border-stone-300 px-4 py-3 text-sm disabled:opacity-50">Mark pending</button>
          <button onClick={() => void save("rented")} className="rounded-lg border border-stone-300 px-4 py-3 text-sm disabled:opacity-50">Mark rented</button>
          <button onClick={() => void save("withdrawn")} className="rounded-lg border border-stone-300 px-4 py-3 text-sm disabled:opacity-50">Withdraw availability</button>
        </div>
      </fieldset>}
    </>}
    {!embedded && <nav aria-label="Property workspace" className="mt-8 flex flex-col gap-4 text-sm text-emerald-900">
      <Link href={`/landlord/properties/${encodeURIComponent(propertyId)}/review`} className="underline">Review checklist</Link>
      <Link href={`/landlord/properties/${encodeURIComponent(propertyId)}/costs`} className="underline">Rental terms and costs</Link>
      <Link href="/landlord/properties" className="underline">Back to my property drafts</Link>
    </nav>}
  </>;
}
