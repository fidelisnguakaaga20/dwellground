"use client";

// Decision 215: everything needed to list a house on one page. Areas are tapped from the
// list of open areas and photos upload when chosen; the rest is saved by the button at the
// bottom, which also confirms the house is free and then asks for the honesty pledge. The
// backend still decides what is complete; this page only shows its checklist.
import Link from "next/link";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";

import { costValues, fitsShortForm, offerBody, RETURNED, STANDARD, type CostValues, type Offer } from "@/features/property/listing-costs";
import { ListingPhotos } from "@/features/property/listing-photos";
import { AccountError, propertyMutation, propertyQuery } from "@/lib/auth-api";

type Draft = { id: string; label: string; state: "draft" | "archived"; version: number; property_type: string | null; bedrooms: number | null; bathrooms: number | null; furnishing: string | null; area_description: string | null; description: string | null; private_address: string | null };
type Place = { id: string; label: string };
type Location = { node_id: string | null; path: Place[]; version: number; property_version: number; can_update: boolean };
type Amenity = "unknown" | "present" | "absent";
type Details = Record<(typeof AMENITIES)[number][0], Amenity> & Record<(typeof SHARING)[number][0], boolean | null> & { version: number; property_version: number; can_update: boolean };
type Check = { key: string; label: string; status: string; issues: string[] };
type Status = { version: number; state: "not_listed" | "listed" | "unlisted" | "removed"; published: boolean; reasons: string[]; checks: Check[]; can_publish: boolean; can_unpublish: boolean; declaration: string };
type Availability = { version: number; property_version: number; offer_version: number | null; fresh: boolean; effective_state: string; can_update: boolean };

const AMENITIES = [["water_supply", "Water supply"], ["electricity_connection", "Electricity connection"], ["parking", "Parking space"], ["fenced_compound", "Fenced compound"], ["security_presence", "Security guard"], ["internet_connection", "Internet connection"]] as const;
const SHARING = [["share_phone", "Renters who enquire may see my phone number"], ["share_whatsapp", "Renters who enquire may reach me on WhatsApp"], ["share_viewing_address", "Share the exact address once a viewing is agreed"]] as const;
const TYPES = [["self_contained", "Self-contained"], ["flat", "Flat"], ["house", "House"]] as const;
const FURNISHING = [["unfurnished", "Unfurnished"], ["semi_furnished", "Semi-furnished"], ["furnished", "Furnished"]] as const;
const SECTION_OF: Record<string, string> = { property_details: "house", area: "area", coverage: "area", costs: "rent", photos: "photos", amenities: "amenities" };
const ELSEWHERE: Record<string, string> = { account: "/account", phone: "/verify-phone" };

const input = "mt-1 w-full rounded-lg border border-stone-300 bg-white px-3 py-2.5 disabled:bg-stone-50";
const HOUSE_FIELDS = ["property_type", "furnishing", "bedrooms", "bathrooms", "area_description", "description", "private_address"] as const;
type HouseValues = Record<(typeof HOUSE_FIELDS)[number], string>;

function houseValues(draft: Draft): HouseValues {
  return Object.fromEntries(HOUSE_FIELDS.map((name) => [name, draft[name] == null ? "" : String(draft[name])])) as HouseValues;
}

// The private name in "My houses" follows the details unless the owner chose their own.
const AUTO_NAME = /^(My house|Self-contained|\d+-bedroom (flat|house))(, .+)?$/;
function houseName(current: string, values: HouseValues, area: string | null): string {
  if (!AUTO_NAME.test(current)) return current;
  const rooms = values.bedrooms;
  const base = values.property_type === "self_contained" ? "Self-contained" : values.property_type && rooms !== "" ? `${rooms}-bedroom ${values.property_type}` : "My house";
  return area ? `${base}, ${area}` : base;
}

function Choice({ name, legend, options, value, onChange, disabled, small }: { name: string; legend: string; options: readonly (readonly [string, string])[]; value: string; onChange: (value: string) => void; disabled?: boolean; small?: boolean }) {
  return <fieldset disabled={disabled} className={small ? "flex items-center justify-between gap-2" : ""}>
    <legend className={small ? "float-left text-sm" : "font-medium"}>{legend}</legend>
    <div className={`flex flex-wrap gap-2 ${small ? "shrink-0" : "mt-1"}`}>{options.map(([option, label]) => <label key={option} className="cursor-pointer">
      <input type="radio" name={name} value={option} checked={value === option} onChange={() => onChange(option)} className="peer sr-only" />
      <span className="block rounded-full border border-stone-300 bg-white px-3 py-1.5 text-sm peer-checked:border-emerald-800 peer-checked:bg-emerald-800 peer-checked:text-white peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-disabled:opacity-50">{label}</span>
    </label>)}</div>
  </fieldset>;
}

function Section({ id, number, title, done, colour, children }: { id: string; number: number; title: string; done: boolean | null; colour: string; children: ReactNode }) {
  return <section id={id} aria-labelledby={`${id}-title`} className="scroll-mt-4 rounded-xl border border-stone-200 bg-white p-3">
    <h2 id={`${id}-title`} className="flex items-center gap-2 text-base font-semibold">
      <span aria-hidden="true" className={`flex size-6 items-center justify-center rounded-full text-xs text-white ${done ? "bg-emerald-700" : colour}`}>{done ? "✓" : number}</span>
      <span className="flex-1">{title}</span>
      {done !== null && <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${done ? "bg-emerald-50 text-emerald-900" : "bg-amber-50 text-amber-900"}`}>{done ? "Done" : "To do"}</span>}
    </h2>
    <div className="mt-2 space-y-3 text-sm">{children}</div>
  </section>;
}

export function ListingForm({ propertyId }: { propertyId: string }) {
  const id = encodeURIComponent(propertyId);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [house, setHouse] = useState<HouseValues | null>(null);
  const [location, setLocation] = useState<Location | null>(null);
  const [areas, setAreas] = useState<Place[] | null>(null);
  const [offer, setOffer] = useState<Offer | null>(null);
  const [costs, setCosts] = useState<CostValues | null>(null);
  const [details, setDetails] = useState<Details | null>(null);
  const [status, setStatus] = useState<Status | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const [missing, setMissing] = useState<Check[]>([]);
  const propertyVersion = useRef(0);
  const [saved, setSaved] = useState({ house: "", costs: "", details: "" });
  const dialog = useRef<HTMLDialogElement>(null);

  const failed = useCallback((failure: unknown, fallback: string) => {
    if (failure instanceof AccountError && failure.status === 401) { window.location.replace("/login"); return; }
    const conflict = failure instanceof AccountError && failure.status === 409;
    setError(conflict ? `${failure.message} Reload the page to see the latest version.` : failure instanceof Error ? failure.message : fallback);
  }, []);

  const loadStatus = useCallback(async (signal?: AbortSignal) => {
    const result = await propertyQuery<Status>(`/${id}/listing`, signal);
    if (!signal?.aborted) setStatus(result);
    return result;
  }, [id]);

  const refreshStatus = useCallback(() => { void loadStatus().catch(() => undefined); }, [loadStatus]);

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    (async () => {
      try {
        const [one, place, rent, extra] = await Promise.all([
          propertyQuery<Draft>(`/${id}`, signal), propertyQuery<Location>(`/${id}/location`, signal),
          propertyQuery<{ offer: Offer | null }>(`/${id}/rental-offer`, signal), propertyQuery<Details>(`/${id}/details`, signal),
        ]);
        if (signal.aborted) return;
        propertyVersion.current = one.version;
        const values = houseValues(one); const money = costValues(rent.offer);
        setSaved({ house: JSON.stringify(values), costs: JSON.stringify(money), details: JSON.stringify(extra) });
        setDraft(one); setHouse(values); setLocation(place); setOffer(rent.offer); setCosts(money); setDetails(extra);
        await loadStatus(signal);
      } catch (failure) { if (!signal.aborted) failed(failure, "This house could not be loaded. Reload to try again."); }
    })();
    fetch("/api/v1/areas", { credentials: "same-origin", cache: "no-store", signal })
      .then(async (response) => { if (!response.ok) throw new Error(); return (await response.json()) as { items: Place[] }; })
      .then((view) => setAreas(view.items.map(({ id: area, label }) => ({ id: area, label }))))
      .catch(() => { if (!signal.aborted) setAreas([]); });
    return () => controller.abort();
  }, [id, failed, loadStatus]);

  const dirty = Boolean(house && costs && details) && (JSON.stringify(house) !== saved.house || JSON.stringify(costs) !== saved.costs || JSON.stringify(details) !== saved.details);
  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => { event.preventDefault(); };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  async function chooseArea(nodeId: string) {
    if (!location || busy) return;
    setBusy(true); setError(""); setNotice("");
    try {
      const result = await propertyMutation<Location>(`/${id}/location`, { node_id: nodeId, expected_version: location.version, expected_property_version: propertyVersion.current });
      propertyVersion.current = result.property_version;
      setLocation(result); await loadStatus();
    } catch (failure) { failed(failure, "The area could not be saved. Try again."); }
    finally { setBusy(false); }
  }

  const areaLabel = location?.path.at(-1)?.label ?? null;
  const shortCosts = fitsShortForm(offer);

  async function saveParts() {
    if (!draft || !house || !costs || !details) return;
    if (JSON.stringify(house) !== saved.house || houseName(draft.label, house, areaLabel) !== draft.label) {
      const number = (value: string) => (value === "" ? null : Number(value));
      const text = (value: string) => value.trim() || null;
      const result = await propertyMutation<Draft>(`/${id}`, {
        expected_version: propertyVersion.current, label: houseName(draft.label, house, areaLabel),
        property_type: house.property_type || null, furnishing: house.furnishing || null, bedrooms: number(house.bedrooms), bathrooms: number(house.bathrooms),
        area_description: text(house.area_description), description: text(house.description), private_address: text(house.private_address),
      });
      propertyVersion.current = result.version; setDraft(result); setSaved((before) => ({ ...before, house: JSON.stringify(house) }));
    }
    if (shortCosts && JSON.stringify(costs) !== saved.costs) {
      const result = await propertyMutation<{ offer: Offer }>(`/${id}/rental-offer`, offerBody(costs, offer?.version ?? 0));
      setOffer(result.offer); setSaved((before) => ({ ...before, costs: JSON.stringify(costs) }));
    }
    if (JSON.stringify(details) !== saved.details) {
      const fields = Object.fromEntries([...AMENITIES, ...SHARING].map(([name]) => [name, details[name]]));
      const result = await propertyMutation<Details>(`/${id}/details`, { ...fields, expected_version: details.version, expected_property_version: propertyVersion.current });
      propertyVersion.current = result.property_version; setDetails(result); setSaved((before) => ({ ...before, details: JSON.stringify(result) }));
    }
  }

  // "force" renews a still-current confirmation for another 7 days.
  async function markAvailability(state: "available" | "rented", force = false) {
    const current = await propertyQuery<Availability>(`/${id}/availability`);
    if (!force && state === "available" && current.fresh && current.effective_state === "available") return;
    if (!current.can_update) return;
    await propertyMutation(`/${id}/availability`, { state, expected_version: current.version, expected_property_version: current.property_version, expected_offer_version: current.offer_version });
  }

  async function submit(list: boolean) {
    if (busy) return;
    setBusy(true); setError(""); setNotice(""); setMissing([]);
    try {
      await saveParts();
      if (!list) { await loadStatus(); setNotice("Saved. Come back any time from My houses to finish."); return; }
      await markAvailability("available");
      const result = await loadStatus();
      const todo = result.checks.filter((item) => item.status !== "complete");
      if (todo.length > 0) {
        setMissing(todo);
        const first = SECTION_OF[todo[0].key];
        if (first) document.getElementById(first)?.scrollIntoView({ behavior: "smooth" });
        return;
      }
      if (result.state === "listed") { setNotice(result.published ? "Saved. Your house is live." : "Saved."); return; }
      if (result.can_publish) { setConfirmed(false); dialog.current?.showModal(); }
    } catch (failure) { failed(failure, "Saving did not finish. Reload the page to check what was saved."); }
    finally { setBusy(false); }
  }

  async function publish() {
    if (!status || busy) return;
    setBusy(true); setError("");
    try {
      const result = await propertyMutation<Status>(`/${id}/listing/publish`, { expected_version: status.version, confirmed });
      setStatus(result); setNotice("Your house is live. Renters can see it now.");
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (failure) { failed(failure, "Listing did not finish. Reload the page to check."); }
    finally { dialog.current?.close(); setBusy(false); }
  }

  async function manage(action: "available" | "rented" | "unpublish") {
    if (!status || busy) return;
    setBusy(true); setError(""); setNotice("");
    try {
      if (action === "unpublish") await propertyMutation(`/${id}/listing/unpublish`, { expected_version: status.version });
      else await markAvailability(action, true);
      await loadStatus();
      setNotice(action === "available" ? "Thanks. Your house stays live for another 7 days." : action === "rented" ? "Marked as rented. Renters no longer see it." : "Your house is off DWELLGROUND. List it again any time.");
    } catch (failure) { failed(failure, "That did not finish. Reload the page to check."); }
    finally { setBusy(false); }
  }

  if (!draft || !house || !location || !costs || !details) return <p role={error ? "alert" : "status"} className={`text-sm ${error ? "text-red-900" : ""}`}>{error || "Loading your house…"}</p>;
  if (draft.state !== "draft") return <p className="text-sm">This house was removed and cannot be listed. <Link href="/landlord/properties" className="text-emerald-900 underline">My houses</Link></p>;

  const check = (...keys: string[]) => (status ? keys.every((key) => (status.checks.find((item) => item.key === key)?.status ?? "complete") === "complete") : null);
  const setH = (name: keyof HouseValues) => (value: string) => setHouse({ ...house, [name]: value });
  const setC = (values: Partial<CostValues>) => setCosts({ ...costs, ...values });
  const removed = status?.state === "removed";
  const listed = status?.state === "listed";
  const period = costs.period === "month" ? "months" : "years";
  const lockedArea = !location.can_update || busy || removed;
  const openIds = new Set(areas?.map((area) => area.id));

  return <>
    <header className="rounded-xl bg-gradient-to-br from-orange-800 via-orange-700 to-amber-700 px-4 py-3 text-white">
      <h1 className="text-xl font-semibold">List your house</h1>
      <p className="mt-0.5 text-sm text-orange-50">Fill in each part, then tap the button at the bottom. Your exact address stays private.</p>
    </header>
    {status && listed && <section aria-label="Listing status" data-testid="listing-status" className={`mt-3 rounded-xl p-3 text-sm ${status.published ? "bg-emerald-50 text-emerald-950" : "bg-amber-50 text-amber-950"}`}>
      <p className="font-semibold">{status.published ? "Your house is live. Renters can see it." : status.reasons.includes("reports") ? "Hidden while DWELLGROUND looks at reports from renters." : status.reasons.includes("availability") ? "Hidden: confirm it is still free to rent." : "Hidden until the parts marked To do are finished."}</p>
      <div className="mt-2 flex flex-wrap gap-2">
        <button type="button" disabled={busy} onClick={() => void manage("available")} className="rounded-lg bg-emerald-800 px-3 py-2 font-medium text-white disabled:opacity-50">Still free to rent</button>
        <button type="button" disabled={busy} onClick={() => void manage("rented")} className="rounded-lg border border-stone-300 bg-white px-3 py-2 font-medium disabled:opacity-50">It is rented now</button>
        <button type="button" disabled={busy} onClick={() => void manage("unpublish")} className="rounded-lg border border-stone-300 bg-white px-3 py-2 font-medium disabled:opacity-50">Take it off DWELLGROUND</button>
      </div>
      {status.published && <Link href={`/listings/${id}`} className="mt-2 inline-block text-emerald-900 underline">See it as renters do</Link>}
    </section>}
    {removed && <p className="mt-3 rounded-xl bg-red-50 p-3 text-sm text-red-950">DWELLGROUND removed this listing. Contact support if you think this is a mistake.</p>}
    {notice && <p role="status" className="mt-3 rounded-lg bg-emerald-50 p-3 text-sm font-medium text-emerald-900">{notice}</p>}

    <form noValidate onSubmit={(event) => { event.preventDefault(); void submit(true); }} className="mt-3 space-y-3" aria-busy={busy}>
      <fieldset disabled={busy || removed} className="contents">
        <Section id="house" number={1} title="The house" done={check("property_details")} colour="bg-orange-600">
          <Choice name="property_type" legend="Type" options={TYPES} value={house.property_type} onChange={setH("property_type")} />
          <div className="grid grid-cols-2 gap-3">
            <div><label htmlFor="house-bedrooms" className="block font-medium">Bedrooms</label><input id="house-bedrooms" type="number" inputMode="numeric" min={0} max={50} value={house.bedrooms} onChange={(event) => setH("bedrooms")(event.target.value)} className={input} /></div>
            <div><label htmlFor="house-bathrooms" className="block font-medium">Bathrooms</label><input id="house-bathrooms" type="number" inputMode="numeric" min={0} max={50} value={house.bathrooms} onChange={(event) => setH("bathrooms")(event.target.value)} className={input} /></div>
          </div>
          <Choice name="furnishing" legend="Furnishing" options={FURNISHING} value={house.furnishing} onChange={setH("furnishing")} />
          <div><label htmlFor="house-description" className="block font-medium">About the house</label><textarea id="house-description" rows={3} maxLength={2000} value={house.description} onChange={(event) => setH("description")(event.target.value)} placeholder="For example: newly painted, tiled floors, prepaid meter" className={input} /></div>
          <div><label htmlFor="house-area" className="block font-medium">About the street</label><input id="house-area" maxLength={200} value={house.area_description} onChange={(event) => setH("area_description")(event.target.value)} placeholder="For example: quiet street near the market" className={input} /></div>
          <div><label htmlFor="house-address" className="block font-medium">Exact address (private)</label><textarea id="house-address" rows={2} maxLength={500} autoComplete="off" value={house.private_address} onChange={(event) => setH("private_address")(event.target.value)} className={input} />
            <p className="mt-1 text-xs text-stone-600">Only shown to a renter after you agree a viewing.</p></div>
        </Section>

        <Section id="area" number={2} title="Area" done={check("area", "coverage")} colour="bg-sky-600">
          {areas === null ? <p role="status">Loading areas…</p> : areas.length === 0 ? <p>DWELLGROUND is not open in any area yet. Please check back soon.</p> : <fieldset disabled={lockedArea}>
            <legend className="font-medium">Tap the area the house is in</legend>
            <div className="mt-1 grid grid-cols-2 gap-2">{areas.map((area) => <label key={area.id} className="cursor-pointer">
              <input type="radio" name="area" value={area.id} checked={location.node_id === area.id} onChange={() => void chooseArea(area.id)} className="peer sr-only" />
              <span className="block rounded-xl border-2 border-sky-200 bg-sky-50 px-3 py-3 text-center font-semibold text-sky-950 peer-checked:border-sky-700 peer-checked:bg-sky-700 peer-checked:text-white peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-disabled:opacity-60">{area.label}</span>
            </label>)}</div>
          </fieldset>}
          {location.node_id && areas && !openIds.has(location.node_id) && <p>Saved area: <strong>{areaLabel ?? "Unknown"}</strong> (not open yet). Tap an open area above.</p>}
          <p className="text-xs text-stone-600">Your area is not listed? We are opening more areas soon.</p>
        </Section>

        <Section id="rent" number={3} title="Rent and charges" done={check("costs")} colour="bg-violet-600">
          {!shortCosts ? <p className="rounded-lg bg-stone-50 p-3">This house has detailed charges. <Link href={`/landlord/properties/${id}/costs`} className="text-emerald-900 underline">Edit rent and charges</Link></p> : <>
            <div className="grid grid-cols-[1fr_auto] gap-3">
              <div><label htmlFor="rent-amount" className="block font-medium">Rent (₦)</label><input id="rent-amount" inputMode="numeric" value={costs.rent} onChange={(event) => setC({ rent: event.target.value })} placeholder="For example: 1500000" className={input} /></div>
              <div><label htmlFor="rent-period" className="block font-medium">Per</label><select id="rent-period" value={costs.period} onChange={(event) => setC({ period: event.target.value })} className={input}><option value="year">Year</option><option value="month">Month</option></select></div>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div><label htmlFor="rent-upfront" className="block font-medium">{period === "years" ? "Years" : "Months"} paid at once</label><input id="rent-upfront" type="number" inputMode="numeric" min={1} max={24} value={costs.upfront} onChange={(event) => setC({ upfront: event.target.value })} className={input} /></div>
              <div><label htmlFor="rent-from" className="block font-medium">Free from</label><input id="rent-from" type="date" value={costs.from} onChange={(event) => setC({ from: event.target.value })} className={input} /></div>
            </div>
            <p className="rounded-lg bg-violet-50 p-2 text-xs text-violet-950">Other charges a renter pays before moving in. Type <strong>0</strong> if there is none. Agency fee is always ₦0.</p>
            {STANDARD.map(({ category, purpose, refundable }) => {
              const amount = costs.amounts[category] ?? "";
              const paid = amount.trim() !== "" && amount.trim() !== "0";
              return <div key={category}>
                <div className="grid grid-cols-[1fr_8rem] items-center gap-3">
                  <label htmlFor={`charge-${category}`} className="font-medium">{purpose} (₦)</label>
                  <input id={`charge-${category}`} inputMode="numeric" value={amount} onChange={(event) => setC({ amounts: { ...costs.amounts, [category]: event.target.value } })} className={`${input} mt-0`} />
                </div>
                {paid && !refundable && <div className="mt-1 grid grid-cols-[1fr_8rem] items-center gap-3"><label htmlFor={`often-${category}`} className="text-xs text-stone-700">How often</label>
                  <select id={`often-${category}`} value={costs.frequencies[category]} onChange={(event) => setC({ frequencies: { ...costs.frequencies, [category]: event.target.value } })} className="rounded-lg border border-stone-300 bg-white px-2 py-1.5 text-sm"><option value="once">Once</option><option value="yearly">Every year</option><option value="monthly">Every month</option></select></div>}
                {paid && refundable && <div className="mt-1"><label htmlFor={`refund-${category}`} className="text-xs text-stone-700">When is it returned?</label>
                  <input id={`refund-${category}`} maxLength={500} value={costs.refunds[category] ?? RETURNED} onChange={(event) => setC({ refunds: { ...costs.refunds, [category]: event.target.value } })} className={`${input} py-1.5 text-xs`} /></div>}
              </div>;
            })}
            <Choice name="other-charges" legend="Any other charge?" options={[["no", "No"], ["yes", "Yes"]]} value={costs.other} onChange={(value) => setC({ other: value as CostValues["other"] })} small />
            {costs.other === "yes" && <div className="grid grid-cols-[1fr_8rem] gap-3">
              <div><label htmlFor="other-name" className="block text-xs font-medium">What is it for?</label><input id="other-name" maxLength={100} value={costs.otherName} onChange={(event) => setC({ otherName: event.target.value })} className={input} /></div>
              <div><label htmlFor="other-amount" className="block text-xs font-medium">Amount (₦)</label><input id="other-amount" inputMode="numeric" value={costs.otherAmount} onChange={(event) => setC({ otherAmount: event.target.value })} className={input} /></div>
            </div>}
          </>}
        </Section>
      </fieldset>

      <Section id="photos" number={4} title="Photos" done={check("photos")} colour="bg-sky-700">
        <ListingPhotos propertyId={propertyId} disabled={busy || Boolean(removed)} onChanged={refreshStatus} />
      </Section>

      <fieldset disabled={busy || removed} className="contents">
        <Section id="amenities" number={5} title="What the house has" done={check("amenities")} colour="bg-teal-600">
          <div className="space-y-2">{AMENITIES.map(([name, label]) => <Choice key={name} small name={name} legend={label} options={[["present", "Yes"], ["absent", "No"]]} value={details[name]} onChange={(value) => setDetails({ ...details, [name]: value as Amenity })} />)}</div>
          <p className="pt-1 font-medium">How renters can reach you</p>
          <div className="space-y-2">{SHARING.map(([name, label]) => <Choice key={name} small name={name} legend={label} options={[["yes", "Yes"], ["no", "No"]]} value={details[name] === null ? "" : details[name] ? "yes" : "no"} onChange={(value) => setDetails({ ...details, [name]: value === "yes" })} />)}</div>
          <p className="text-xs text-stone-600">Renters can always message you in the app for free.</p>
        </Section>
      </fieldset>

      {missing.length > 0 && <section role="alert" aria-label="Still to do" className="rounded-xl bg-amber-50 p-3 text-sm text-amber-950">
        <p className="font-semibold">Almost there. Please finish:</p>
        <ul className="mt-1 space-y-1">{missing.map((item) => <li key={item.key}>
          {SECTION_OF[item.key] ? <a href={`#${SECTION_OF[item.key]}`} className="underline">{item.label}</a> : ELSEWHERE[item.key] ? <Link href={ELSEWHERE[item.key]} className="underline">{item.label}</Link> : item.label}
          {item.issues[0] && <span className="block text-xs">{item.issues[0]}</span>}
        </li>)}</ul>
      </section>}
      {error && <p role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-900">{error}</p>}
      {!removed && <div className="space-y-2">
        <p className="text-xs text-stone-600">Tapping the button also confirms the house is free to rent now.</p>
        <button disabled={busy} className="w-full rounded-xl bg-orange-700 px-5 py-3.5 text-base font-semibold text-white hover:bg-orange-800 disabled:opacity-60">{busy ? "Saving…" : listed ? "Save changes" : "List my house"}</button>
        <button type="button" disabled={busy} onClick={() => void submit(false)} className="w-full rounded-xl border border-stone-300 bg-white px-5 py-2.5 text-sm font-medium disabled:opacity-60">Save and finish later</button>
      </div>}
    </form>
    <Link href="/landlord/properties" className="mt-4 inline-block text-sm text-emerald-900 underline">My houses</Link>

    <dialog ref={dialog} aria-labelledby="declaration-heading" className="m-auto w-[min(32rem,calc(100%-2rem))] rounded-2xl bg-white p-5 text-stone-950 backdrop:bg-stone-950/50">
      <h2 id="declaration-heading" className="text-xl font-semibold">Before you list</h2>
      <p className="mt-3 text-sm leading-relaxed">{status?.declaration}</p>
      <label className="mt-4 flex items-start gap-3 text-sm font-medium">
        <input type="checkbox" checked={confirmed} onChange={(event) => setConfirmed(event.target.checked)} className="mt-1 size-4" />
        <span>I confirm</span>
      </label>
      <div className="mt-5 flex flex-col gap-2">
        <button type="button" onClick={() => void publish()} disabled={!confirmed || busy} className="rounded-xl bg-orange-700 px-5 py-3 font-semibold text-white disabled:opacity-50">List my house now</button>
        <button type="button" onClick={() => dialog.current?.close()} className="rounded-xl border border-stone-300 px-5 py-2.5 font-medium">Cancel</button>
      </div>
    </dialog>
  </>;
}
