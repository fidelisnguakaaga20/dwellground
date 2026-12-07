"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { AccountError, propertyMutation, propertyQuery } from "@/lib/auth-api";

const amenities = {
  water_supply: "Water supply", electricity_connection: "Electricity connection", parking: "Parking",
  fenced_compound: "Fenced compound", security_presence: "Security personnel", internet_connection: "Internet connection",
};
const choices = {
  share_phone: "Allow phone sharing with an eligible tenant",
  share_whatsapp: "Allow WhatsApp contact sharing with an eligible tenant",
  share_viewing_address: "Allow exact-address sharing for a confirmed viewing",
};
type Amenity = "unknown" | "present" | "absent";
type Values = Record<keyof typeof amenities, Amenity> & Record<keyof typeof choices, boolean | null>;
type Details = Values & { version: number; property_version: number; can_update: boolean; complete: boolean; issues: string[]; updated_at: string | null };

export function ListingDetailsView({ propertyId, embedded = false }: { propertyId: string; embedded?: boolean }) {
  const [data, setData] = useState<Details | null>(null);
  const [values, setValues] = useState<Values | null>(null);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const generation = useRef(0);
  const path = `/${encodeURIComponent(propertyId)}/details`;
  const invalidate = useCallback(() => { generation.current++; }, []);
  const clear = useCallback(() => { invalidate(); setData(null); setValues(null); setNotice(""); }, [invalidate]);
  const load = useCallback(async (signal?: AbortSignal) => {
    const current = ++generation.current;
    setBusy(true); setNotice(""); setData(null); setValues(null);
    try {
      const result = await propertyQuery<Details>(path, signal);
      if (signal?.aborted || current !== generation.current) return;
      setData(result); setValues(result); setError("");
    } catch (failure) {
      if (signal?.aborted || current !== generation.current) return;
      if (failure instanceof AccountError && failure.status === 401) window.location.replace("/login");
      setError(failure instanceof Error ? failure.message : "Unable to load. Reload to try again.");
    } finally { if (!signal?.aborted && current === generation.current) setBusy(false); }
  }, [path]);
  useEffect(() => {
    const controller = new AbortController();
    const refresh = () => { void load(controller.signal); };
    const checkAccess = async () => {
      const current = generation.current;
      try { await propertyQuery<Details>(path, controller.signal); }
      catch (failure) {
        if (controller.signal.aborted || current !== generation.current) return;
        clear(); setBusy(false);
        if (failure instanceof AccountError && failure.status === 401) window.location.replace("/login");
        setError(failure instanceof Error ? failure.message : "Access could not be checked. Reload before continuing.");
      }
    };
    refresh();
    // Recheck access on focus while preserving unsaved edits after successful checks.
    window.addEventListener("pageshow", refresh); window.addEventListener("pagehide", clear);
    window.addEventListener("focus", checkAccess);
    return () => { controller.abort(); invalidate(); window.removeEventListener("pageshow", refresh); window.removeEventListener("pagehide", clear); window.removeEventListener("focus", checkAccess); };
  }, [clear, invalidate, load, path]);

  async function save(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!data || !values || busy || !data.can_update) return;
    const current = ++generation.current;
    setBusy(true); setError(""); setNotice("");
    const fields = Object.fromEntries([...Object.keys(amenities), ...Object.keys(choices)].map((name) => [name, values[name as keyof Values]]));
    try {
      const result = await propertyMutation<Details>(path, { ...fields, expected_version: data.version, expected_property_version: data.property_version });
      if (current !== generation.current) return;
      setData(result); setValues(result); setNotice("Private choices saved. Check availability again before submitting for review.");
    } catch (failure) {
      if (current !== generation.current) return;
      setData(null); setValues(null);
      setError(failure instanceof Error ? failure.message : "Unable to save. Reload to check the actual outcome before trying again.");
    } finally { if (current === generation.current) setBusy(false); }
  }

  return <>
    {!embedded && <><h1 className="text-2xl font-semibold">Amenities and sharing choices</h1>
    <p className="mt-4 text-sm leading-relaxed">Record what the unit offers and choose how contact details may be shared in future. These are owner statements; they do not verify service quality or publish the property.</p></>}
    <p className="mt-4 rounded-lg bg-amber-50 p-4 text-sm">Saving shares no phone number, WhatsApp contact or address. Future contact sharing requires your current permission and an eligible tenant/listing; exact addresses also require a confirmed viewing with named participants. Previously copied details cannot be recalled.</p>
    {error && <p role="alert" className="mt-4 text-sm text-red-900">{error}</p>}
    {notice && <p role="status" className="mt-4 text-sm text-emerald-900">{notice}</p>}
    <button disabled={busy} onClick={() => void load()} className="mt-5 text-sm text-emerald-900 underline disabled:opacity-50">Reload amenities and choices</button>
    {!data || !values ? <p role="status" className="mt-5">{busy ? "Loading amenities and choices…" : "Choices unavailable. Reload before trying again."}</p> : <>
      <section aria-label="Saved choices" className="mt-5 rounded-lg bg-stone-50 p-4 text-sm">
        <p>Saved answers: <strong data-testid="details-status">{data.complete ? "Complete" : "Incomplete"}</strong> · Version {data.version}</p>
        {data.updated_at && <p className="mt-2">Last saved: <time dateTime={data.updated_at}>{new Date(data.updated_at).toLocaleString("en-NG")}</time></p>}
        {data.issues.map((issue) => <p key={issue} className="mt-2">{issue}</p>)}
        {!data.can_update && <p className="mt-2">This property is archived. Saved choices are read-only.</p>}
      </section>
      <form onSubmit={(event) => void save(event)} className="mt-6" aria-busy={busy}>
        <fieldset disabled={busy || !data.can_update} className="space-y-4">
          <legend className="mb-3 text-lg font-semibold">Amenities reported by you</legend>
          <p className="text-sm">Choose unknown when you have not checked. Present does not promise uninterrupted supply or service quality.</p>
          {(Object.entries(amenities) as [keyof typeof amenities, string][]).map(([key, label]) => <div key={key} className="text-sm"><label htmlFor={`amenity-${key}`} className="block">{label}</label>
            <select id={`amenity-${key}`} value={values[key]} onChange={(event) => setValues({ ...values, [key]: event.target.value as Amenity })} className="mt-2 block w-full rounded-lg border border-stone-300 bg-white p-3">
              <option value="unknown">Unknown</option><option value="present">Present</option><option value="absent">Absent</option>
            </select>
          </div>)}
        </fieldset>
        <fieldset disabled={busy || !data.can_update} className="mt-7 space-y-4">
          <legend className="mb-3 text-lg font-semibold">Your sharing choices</legend>
          <p className="text-sm">No choice is preselected. No is a complete answer. Future in-app enquiries are free and do not require direct contact sharing.</p>
          {(Object.entries(choices) as [keyof typeof choices, string][]).map(([key, label]) => <div key={key} className="text-sm"><label htmlFor={`sharing-${key}`} className="block">{label}</label>
            <select id={`sharing-${key}`} value={values[key] === null ? "unknown" : values[key] ? "yes" : "no"} onChange={(event) => setValues({ ...values, [key]: event.target.value === "unknown" ? null : event.target.value === "yes" })} className="mt-2 block w-full rounded-lg border border-stone-300 bg-white p-3">
              <option value="unknown">Not decided</option><option value="yes">Yes, subject to these conditions</option><option value="no">No</option>
            </select>
          </div>)}
        </fieldset>
        {data.can_update && <button disabled={busy} className="mt-6 rounded-lg bg-emerald-900 px-4 py-3 text-sm text-white disabled:opacity-50">Save amenities and choices</button>}
      </form>
    </>}
    {!embedded && <nav aria-label="Property workspace" className="mt-8 flex flex-col gap-4 text-sm text-emerald-900">
      <Link href={`/landlord/properties/${encodeURIComponent(propertyId)}/review`} className="underline">Review checklist</Link>
      <Link href={`/landlord/properties/${encodeURIComponent(propertyId)}/availability`} className="underline">Rental availability</Link>
      <Link href="/landlord/properties" className="underline">Back to my property drafts</Link>
    </nav>}
  </>;
}
