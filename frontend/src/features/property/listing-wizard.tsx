"use client";

// Decision 212: one guided path to list a house. Six short steps on one page with a
// progress bar and Next/Back, reusing each step's own screen and save rules.
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState, type FormEvent, type ReactNode } from "react";

import { LocationView } from "@/features/property/location-view";
import { ListingDetailsView } from "@/features/property/listing-details-view";
import { OwnerListingView } from "@/features/property/owner-listing-view";
import { PropertyPhotosView } from "@/features/property/property-photos-view";
import { RentalAvailabilityView } from "@/features/property/rental-availability-view";
import { RentalCostsView } from "@/features/property/rental-costs-view";
import { AccountError, propertyMutation, propertyQuery } from "@/lib/auth-api";

type Check = { key: string; status: "complete" | "missing" | "pending" | "blocked" };
type Status = { published: boolean; checks: Check[] };

export const STEPS = [
  { title: "House details", help: "Tell renters about the house. The exact address stays private until you agree a viewing.", keys: ["property_details"] },
  { title: "Area", help: "Choose the area the house is in.", keys: ["area", "coverage"] },
  { title: "Rent and costs", help: "Enter the rent and every charge a renter pays to move in. The agency fee is always ₦0.", keys: ["costs"] },
  { title: "Photos", help: "Add clear photos. Each one is virus-checked first, which takes a few seconds.", keys: ["photos"] },
  { title: "Amenities", help: "Say what the house has and how renters may contact you.", keys: ["amenities"] },
  { title: "Go live", help: "Confirm the house is free to rent, then list it.", keys: ["availability", "phone", "account"] },
];

export function ListingWizard({ propertyId, step }: { propertyId: string; step: number }) {
  const [status, setStatus] = useState<Status | null>(null);
  const id = encodeURIComponent(propertyId);
  const load = useCallback(async (signal?: AbortSignal) => {
    try {
      const result = await propertyQuery<Status>(`/${id}/listing`, signal);
      if (!signal?.aborted) setStatus(result);
    } catch (failure) {
      if (failure instanceof AccountError && failure.status === 401) window.location.replace("/login");
    }
  }, [id]);
  useEffect(() => {
    const controller = new AbortController();
    const refresh = () => { void load(controller.signal); };
    refresh();
    window.addEventListener("focus", refresh);
    return () => { controller.abort(); window.removeEventListener("focus", refresh); };
  }, [load]);

  // A check the backend does not list (such as the phone before texts work) is not needed.
  const done = (index: number) => Boolean(status) && STEPS[index].keys.every((key) => (status!.checks.find((item) => item.key === key)?.status ?? "complete") === "complete");
  const current = STEPS[step - 1];
  const href = (number: number) => `/landlord/properties/${id}/list?step=${number}`;
  return <>
    <header className="rounded-xl bg-gradient-to-br from-orange-800 via-orange-700 to-amber-700 px-4 py-3 text-white">
      <h1 className="text-xl font-semibold">List your house</h1>
      <p className="mt-0.5 text-sm text-orange-50">Step {step} of {STEPS.length}: {current.title}{status?.published ? " · Your house is live" : ""}</p>
    </header>
    <nav aria-label="Listing steps" className="mt-3">
      <ol className="flex items-center justify-between gap-1">
        {STEPS.map((item, index) => {
          const number = index + 1;
          const here = number === step;
          return <li key={item.title} className="flex-1">
            <Link href={href(number)} aria-current={here ? "step" : undefined} aria-label={`Step ${number}: ${item.title}${done(index) ? " (done)" : ""}`}
              className={`flex h-8 items-center justify-center rounded-full text-xs font-semibold focus-visible:outline-2 focus-visible:outline-offset-2 ${here ? "bg-orange-700 text-white" : done(index) ? "bg-emerald-100 text-emerald-900" : "bg-stone-100 text-stone-700"}`}>
              {done(index) && !here ? "✓" : number}
            </Link>
          </li>;
        })}
      </ol>
    </nav>
    <h2 className="mt-4 text-lg font-semibold">{current.title}</h2>
    <p className="mt-1 text-sm text-stone-700">{current.help}</p>
    <div className="mt-2">
      {step === 1 && <HouseStep propertyId={propertyId} next={href(2)} />}
      {step === 2 && <LocationView propertyId={propertyId} embedded />}
      {step === 3 && <RentalCostsView propertyId={propertyId} embedded />}
      {step === 4 && <PropertyPhotosView propertyId={propertyId} embedded />}
      {step === 5 && <ListingDetailsView propertyId={propertyId} embedded />}
      {step === 6 && <>
        <RentalAvailabilityView propertyId={propertyId} embedded />
        <div className="mt-6 border-t border-stone-200 pt-4"><OwnerListingView propertyId={propertyId} embedded onChanged={() => void load()} /></div>
      </>}
    </div>
    <div className="mt-6 flex items-center justify-between gap-3 border-t border-stone-200 pt-4">
      {step > 1 ? <Link href={href(step - 1)} className="rounded-lg border border-stone-300 px-4 py-2.5 text-sm font-medium focus-visible:outline-2 focus-visible:outline-offset-4">Back</Link> : <span />}
      {step < STEPS.length && <Link href={href(step + 1)} className="rounded-lg bg-orange-700 px-4 py-2.5 text-sm font-semibold text-white hover:bg-orange-800 focus-visible:outline-2 focus-visible:outline-offset-4">Next: {STEPS[step].title}</Link>}
    </div>
    <p className="mt-3 text-xs text-stone-600">Press each step&rsquo;s Save button before Next. You can stop and come back any time from <Link href="/landlord/properties" className="text-emerald-900 underline">My houses</Link>.</p>
  </>;
}

type Draft = { id: string; label: string; state: string; version: number; property_type: string | null; bedrooms: number | null; bathrooms: number | null; furnishing: string | null; area_description: string | null; description: string | null; private_address: string | null };
const input = "mt-1 w-full rounded-lg border border-stone-300 px-3 py-2.5";

function HouseStep({ propertyId, next }: { propertyId: string; next: string }) {
  const router = useRouter();
  const [draft, setDraft] = useState<Draft | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const path = `/${encodeURIComponent(propertyId)}`;
  useEffect(() => {
    const controller = new AbortController();
    propertyQuery<Draft>(path, controller.signal).then((result) => { if (!controller.signal.aborted) setDraft(result); }).catch((failure: unknown) => {
      if (controller.signal.aborted) return;
      if (failure instanceof AccountError && failure.status === 401) window.location.replace("/login");
      setError(failure instanceof Error ? failure.message : "This house could not be loaded.");
    });
    return () => controller.abort();
  }, [path]);

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!draft) return;
    const data = new FormData(event.currentTarget);
    const text = (name: string) => String(data.get(name) ?? "").trim();
    const count = (name: string) => (text(name) === "" ? null : Number(text(name)));
    setBusy(true); setError("");
    try {
      await propertyMutation<Draft>(path, {
        expected_version: draft.version, label: text("label"), property_type: text("property_type") || null, bedrooms: count("bedrooms"), bathrooms: count("bathrooms"),
        furnishing: text("furnishing") || null, area_description: text("area_description"), description: text("description"), private_address: text("private_address"),
      });
      router.push(next);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Unable to save. Reload and try again.");
      setBusy(false);
    }
  }

  if (!draft) return <p role={error ? "alert" : "status"} className={`mt-3 text-sm ${error ? "text-red-900" : ""}`}>{error || "Loading…"}</p>;
  if (draft.state !== "draft") return <p className="mt-3 text-sm">This house is archived and cannot be listed.</p>;
  const field = (id: string, label: string, control: ReactNode) => <div><label htmlFor={`house-${id}`} className="block font-medium">{label}</label>{control}</div>;
  return <form onSubmit={(event) => void save(event)} className="mt-3 space-y-3 text-sm" aria-busy={busy}>
    {field("label", "Name for this house (only you see it)", <input id="house-label" name="label" required minLength={2} maxLength={100} defaultValue={draft.label} className={input} />)}
    <div className="grid grid-cols-2 gap-3">
      {field("type", "Type", <select id="house-type" name="property_type" required defaultValue={draft.property_type ?? ""} className={input}><option value="">Choose</option><option value="self_contained">Self-contained</option><option value="flat">Flat</option><option value="house">House</option></select>)}
      {field("furnishing", "Furnishing", <select id="house-furnishing" name="furnishing" required defaultValue={draft.furnishing ?? ""} className={input}><option value="">Choose</option><option value="unfurnished">Unfurnished</option><option value="semi_furnished">Semi-furnished</option><option value="furnished">Furnished</option></select>)}
      {field("bedrooms", "Bedrooms", <input id="house-bedrooms" name="bedrooms" type="number" required min={0} max={50} defaultValue={draft.bedrooms ?? ""} className={input} />)}
      {field("bathrooms", "Bathrooms", <input id="house-bathrooms" name="bathrooms" type="number" required min={0} max={50} defaultValue={draft.bathrooms ?? ""} className={input} />)}
    </div>
    {field("area", "About the area", <input id="house-area" name="area_description" required maxLength={200} defaultValue={draft.area_description ?? ""} placeholder="For example: quiet street near the market" className={input} />)}
    {field("description", "About the house", <textarea id="house-description" name="description" required maxLength={2000} rows={3} defaultValue={draft.description ?? ""} className={input} />)}
    {field("address", "Exact address (private)", <textarea id="house-address" name="private_address" required autoComplete="off" maxLength={500} rows={2} defaultValue={draft.private_address ?? ""} className={input} />)}
    {error && <p role="alert" className="text-red-900">{error}</p>}
    <button disabled={busy} className="w-full rounded-lg bg-orange-700 px-5 py-3 font-semibold text-white hover:bg-orange-800 disabled:opacity-60">{busy ? "Saving…" : "Save and continue"}</button>
  </form>;
}
