"use client";

// Decision 215: everything needed to list a house on one page. Areas are tapped from the
// list of open areas and photos upload when chosen; the rest is saved by the button at the
// bottom, which also confirms the house is free and then asks for the honesty pledge. The
// backend still decides what is complete; this page only shows its checklist.
import Link from "next/link";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";

import { FACTS, QUESTIONS, type Fact } from "@/features/listing/street";
import { costValues, fitsShortForm, koboOrBad, offerBody, RETURNED, STANDARD, type CostValues, type Offer } from "@/features/property/listing-costs";
import { ListingPhotos } from "@/features/property/listing-photos";
import { AccountError, propertyMutation, propertyQuery } from "@/lib/auth-api";

type Draft = { id: string; label: string; state: "draft" | "archived"; version: number; property_type: string | null; bedrooms: number | null; bathrooms: number | null; furnishing: string | null; area_description: string | null; description: string | null; private_address: string | null };
type Place = { id: string; label: string };
type Location = { node_id: string | null; path: Place[]; version: number; property_version: number; can_update: boolean };
type Amenity = "unknown" | "present" | "absent";
type Details = Record<(typeof AMENITIES)[number][0], Amenity> & Record<(typeof SHARING)[number][0], boolean | null> & { version: number; property_version: number; can_update: boolean };
type Street = Record<Fact, string> & { version: number; property_version: number; can_update: boolean; agreed: Partial<Record<Fact, number>>; disputed: Fact[] };
const streetAnswers = (street: Street) => JSON.stringify(FACTS.map((fact) => street[fact]));
type Check = { key: string; label: string; status: string; issues: string[] };
type Status = { version: number; state: "not_listed" | "listed" | "unlisted" | "removed"; published: boolean; reasons: string[]; checks: Check[]; can_publish: boolean; can_unpublish: boolean; declaration: string };
type Availability = { version: number; property_version: number; offer_version: number | null; fresh: boolean; effective_state: string; can_update: boolean };

const AMENITIES = [["water_supply", "Water supply"], ["electricity_connection", "Electricity connection"], ["parking", "Parking space"], ["fenced_compound", "Fenced compound"], ["security_presence", "Security guard"], ["internet_connection", "Internet connection"]] as const;
const SHARING = [["share_phone", "Renters may see my phone number"], ["share_whatsapp", "Renters may reach me on WhatsApp"], ["share_viewing_address", "Share the exact address once a viewing is agreed"]] as const;
const TYPES = [["self_contained", "Self-contained"], ["flat", "Flat"], ["house", "House"]] as const;
const FURNISHING = [["unfurnished", "Unfurnished"], ["semi_furnished", "Semi-furnished"], ["furnished", "Furnished"]] as const;
const SECTION_OF: Record<string, string> = { property_details: "house", area: "area", coverage: "area", costs: "rent", photos: "photos", amenities: "amenities" };
const ELSEWHERE: Record<string, string> = { account: "/account", phone: "/verify-phone" };
// Decision 238: after confirming the phone, come straight back to this form.
const elsewhere = (key: string, propertyId: string) => key === "phone" ? `/verify-phone?next=${encodeURIComponent(`/landlord/properties/${encodeURIComponent(propertyId)}/list`)}` : ELSEWHERE[key];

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

// Decision 216: boxes the listing needs, checked as the owner types. Each problem names the
// element id to outline in red (an input id, or a group's wrapper id) and its section.
type Problem = { field: string; section: string; message: string };
// Decision 219: the two descriptions are public, so they must not carry contact details.
// Same pattern as CONTACT in backend/app/services/area_observation.py; the backend hides any
// text that matches it, so this only warns the owner before that happens.
const CONTACT = /[^\s@]+@[^\s@]+\.[^\s@]+|(?<!\w)@\w|https?:\/\/|\bwww\.|\b[\w-]+\.(?:com|ng|org|net|io|co)\b|(?:\+?\d[\s().-]*){7,}/i;
function findProblems(house: HouseValues, costs: CostValues, details: Details, areaOk: boolean, shortCosts: boolean): Problem[] {
  const list: Problem[] = [];
  const add = (field: string, section: string, message: string) => list.push({ field, section, message });
  const count = (field: string, value: string, what: string) => {
    if (value.trim() === "") add(field, "house", `Enter the number of ${what}.`);
    else if (!/^\d{1,2}$/.test(value.trim()) || Number(value) > 50) add(field, "house", "Enter a whole number.");
  };
  if (!house.property_type) add("house-type", "house", "Choose the type of house.");
  count("house-bedrooms", house.bedrooms, "bedrooms");
  count("house-bathrooms", house.bathrooms, "bathrooms");
  if (!house.furnishing) add("house-furnishing", "house", "Choose one.");
  const noContacts = "Remove phone numbers, emails and links. Renters reach you in the app.";
  // Decision 244: the house description is optional; the street stays required.
  if (CONTACT.test(house.description)) add("house-description", "house", noContacts);
  if (!house.area_description.trim()) add("house-area", "house", "Enter the street name or a nearby landmark.");
  else if (CONTACT.test(house.area_description)) add("house-area", "house", noContacts);
  if (!house.private_address.trim()) add("house-address", "house", "Enter the exact address.");
  if (!areaOk) add("area-choice", "area", "Tap the area the house is in.");
  if (shortCosts) {
    const rent = koboOrBad(costs.rent);
    if (rent === null) add("rent-amount", "rent", "Enter the rent.");
    else if (rent === undefined) add("rent-amount", "rent", "Numbers only, for example 1500000.");
    else if (rent <= 0) add("rent-amount", "rent", "Rent must be more than ₦0.");
    if (!/^\d{1,2}$/.test(costs.upfront.trim()) || Number(costs.upfront) < 1 || Number(costs.upfront) > 24) add("rent-upfront", "rent", "Enter a number from 1 to 24.");
    if (!costs.from) add("rent-from", "rent", "Choose a date.");
    for (const { category, refundable } of STANDARD) {
      const amount = koboOrBad(costs.amounts[category] ?? "");
      if (amount === null) add(`charge-${category}`, "rent", "Type 0 if there is none.");
      else if (amount === undefined) add(`charge-${category}`, "rent", "Numbers only, for example 50000.");
      else if (amount > 0 && refundable && !(costs.refunds[category] ?? "").trim()) add(`refund-${category}`, "rent", "Say when it is returned.");
    }
    if (costs.other === "") add("other-charges", "rent", "Choose No or Yes.");
    if (costs.other === "yes") {
      if (costs.otherName.trim().length < 2) add("other-name", "rent", "Say what it is for.");
      const other = koboOrBad(costs.otherAmount);
      if (other === null || other === undefined || other <= 0) add("other-amount", "rent", "Enter the amount.");
    }
  }
  for (const [name] of AMENITIES) if (details[name] === "unknown") add(`amenity-${name}`, "amenities", "Choose Yes or No.");
  for (const [name] of SHARING) if (details[name] === null) add(`amenity-${name}`, "amenities", "Choose Yes or No.");
  return list;
}

function Choice({ name, legend, options, value, onChange, disabled, small, field, error }: { name: string; legend: string; options: readonly (readonly [string, string])[]; value: string; onChange: (value: string) => void; disabled?: boolean; small?: boolean; field?: string; error?: string }) {
  return <div id={field}>
    <fieldset disabled={disabled} aria-describedby={error ? `${field}-error` : undefined} className={`${small ? "flex items-center justify-between gap-2" : ""} ${error ? "rounded-lg ring-2 ring-red-600 ring-offset-4" : ""}`}>
      <legend className={small ? "float-left text-sm" : "font-medium"}>{legend}</legend>
      <div className={`flex flex-wrap gap-2 ${small ? "shrink-0" : "mt-1"}`}>{options.map(([option, label]) => <label key={option} className="cursor-pointer">
        <input type="radio" name={name} value={option} checked={value === option} onChange={() => onChange(option)} className="peer sr-only" />
        <span className="block rounded-full border border-stone-300 bg-white px-3 py-1.5 text-sm peer-checked:border-emerald-800 peer-checked:bg-emerald-800 peer-checked:text-white peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-disabled:opacity-50">{label}</span>
      </label>)}</div>
    </fieldset>
    {error && <p id={`${field}-error`} className="mt-2 text-xs font-medium text-red-700">{error}</p>}
  </div>;
}

function ownerShare(id: string, origin: string) {
  return `https://wa.me/?text=${encodeURIComponent(`My house is for rent on DWELLGROUND. No agent, no agency fee: ${origin}/listings/${id}`)}`;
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
  const [street, setStreet] = useState<Street | null>(null);
  const [status, setStatus] = useState<Status | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [toast, setToast] = useState<{ text: string; bad: boolean; at: number } | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const [missing, setMissing] = useState<Check[]>([]);
  const [showAll, setShowAll] = useState(false);
  const [touched, setTouched] = useState<ReadonlySet<string>>(new Set());
  const propertyVersion = useRef(0);
  const [saved, setSaved] = useState({ house: "", costs: "", details: "", street: "" });
  const dialog = useRef<HTMLDialogElement>(null);
  const jumpTo = useRef<string | null>(null);

  // After a list attempt, go to the first red box once the form is usable again.
  useEffect(() => {
    if (busy || !jumpTo.current) return;
    const target = document.getElementById(jumpTo.current);
    jumpTo.current = null;
    target?.scrollIntoView({ behavior: "smooth", block: "center" });
    if (target instanceof HTMLInputElement || target instanceof HTMLTextAreaElement) target.focus({ preventScroll: true });
  }, [busy]);

  // Decision 216: a short pop-up above the bottom menu confirms every action that saves.
  const say = useCallback((text: string, bad = false) => setToast({ text, bad, at: Date.now() }), []);
  useEffect(() => {
    if (!toast) return;
    const timer = window.setTimeout(() => setToast(null), toast.bad ? 6000 : 4000);
    return () => window.clearTimeout(timer);
  }, [toast]);

  const failed = useCallback((failure: unknown, fallback: string) => {
    if (failure instanceof AccountError && failure.status === 401) { window.location.replace("/login"); return; }
    const conflict = failure instanceof AccountError && failure.status === 409;
    setError(conflict ? `${failure.message} Reload the page to see the latest version.` : failure instanceof Error ? failure.message : fallback);
    say("Not saved. See the red note near the bottom.", true);
  }, [say]);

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
        const [one, place, rent, extra, road] = await Promise.all([
          propertyQuery<Draft>(`/${id}`, signal), propertyQuery<Location>(`/${id}/location`, signal),
          propertyQuery<{ offer: Offer | null }>(`/${id}/rental-offer`, signal), propertyQuery<Details>(`/${id}/details`, signal),
          propertyQuery<Street>(`/${id}/street`, signal),
        ]);
        if (signal.aborted) return;
        propertyVersion.current = one.version;
        const values = houseValues(one); const money = costValues(rent.offer);
        setSaved({ house: JSON.stringify(values), costs: JSON.stringify(money), details: JSON.stringify(extra), street: streetAnswers(road) });
        setDraft(one); setHouse(values); setLocation(place); setOffer(rent.offer); setCosts(money); setDetails(extra); setStreet(road);
        await loadStatus(signal);
      } catch (failure) { if (!signal.aborted) failed(failure, "This house could not be loaded. Reload to try again."); }
    })();
    fetch("/api/v1/areas", { credentials: "same-origin", cache: "no-store", signal })
      .then(async (response) => { if (!response.ok) throw new Error(); return (await response.json()) as { items: Place[] }; })
      .then((view) => setAreas(view.items.map(({ id: area, label }) => ({ id: area, label }))))
      .catch(() => { if (!signal.aborted) setAreas([]); });
    return () => controller.abort();
  }, [id, failed, loadStatus]);

  const dirty = Boolean(house && costs && details && street) && (JSON.stringify(house) !== saved.house || JSON.stringify(costs) !== saved.costs || JSON.stringify(details) !== saved.details || streetAnswers(street!) !== saved.street);
  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => { event.preventDefault(); };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  async function chooseArea(nodeId: string) {
    if (!location || busy) return;
    setBusy(true); setError("");
    try {
      const result = await propertyMutation<Location>(`/${id}/location`, { node_id: nodeId, expected_version: location.version, expected_property_version: propertyVersion.current });
      propertyVersion.current = result.property_version;
      setLocation(result);
      say(`Area saved: ${areas?.find((area) => area.id === nodeId)?.label ?? result.path.at(-1)?.label ?? "done"}.`);
      await loadStatus();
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
    if (street && streetAnswers(street) !== saved.street) {
      const fields = Object.fromEntries(FACTS.map((fact) => [fact, street[fact]]));
      const result = await propertyMutation<Street>(`/${id}/street`, { ...fields, expected_version: street.version, expected_property_version: propertyVersion.current });
      propertyVersion.current = result.property_version; setStreet(result); setSaved((before) => ({ ...before, street: streetAnswers(result) }));
    }
  }

  // "force" renews a still-current confirmation for another 7 days.
  async function markAvailability(state: "available" | "rented", force = false) {
    const current = await propertyQuery<Availability>(`/${id}/availability`);
    if (!force && state === "available" && current.fresh && current.effective_state === "available") return;
    if (!current.can_update) return;
    await propertyMutation(`/${id}/availability`, { state, expected_version: current.version, expected_property_version: current.property_version, expected_offer_version: current.offer_version });
  }

  function areaIsOpen(): boolean {
    if (!location?.node_id) return false;
    return !areas || areas.length === 0 || areas.some((area) => area.id === location.node_id);
  }

  async function submit(list: boolean) {
    if (busy || !house || !costs || !details) return;
    const problems = findProblems(house, costs, details, areaIsOpen(), shortCosts);
    if (list) setShowAll(true);
    setBusy(true); setError(""); setMissing([]);
    try {
      await saveParts();
      if (!list) { await loadStatus(); say("Saved. Come back any time from My houses to finish."); return; }
      await markAvailability("available");
      const result = await loadStatus();
      const todo = result.checks.filter((item) => item.status !== "complete");
      if (todo.length > 0 || problems.length > 0) {
        setMissing(todo);
        say("Almost there. Fill in the parts marked in red.", true);
        jumpTo.current = problems[0]?.field ?? SECTION_OF[todo[0]?.key] ?? null;
        return;
      }
      if (result.state === "listed") { say(result.published ? "Saved. Your house is live." : "Saved."); return; }
      if (result.can_publish) { setConfirmed(false); dialog.current?.showModal(); }
    } catch (failure) { failed(failure, "Saving did not finish. Reload the page to check what was saved."); }
    finally { setBusy(false); }
  }

  async function publish() {
    if (!status || busy) return;
    setBusy(true); setError("");
    try {
      const result = await propertyMutation<Status>(`/${id}/listing/publish`, { expected_version: status.version, confirmed });
      setStatus(result); say("Your house is live. Renters can see it now.");
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (failure) { failed(failure, "Listing did not finish. Reload the page to check."); }
    finally { dialog.current?.close(); setBusy(false); }
  }

  async function manage(action: "available" | "rented" | "unpublish") {
    if (!status || busy) return;
    setBusy(true); setError("");
    try {
      if (action === "unpublish") await propertyMutation(`/${id}/listing/unpublish`, { expected_version: status.version });
      else await markAvailability(action, true);
      await loadStatus();
      say(action === "available" ? "Thanks. Your house stays live for another 7 days." : action === "rented" ? "Marked as rented. Renters no longer see it." : "Your house is off DWELLGROUND. List it again any time.");
    } catch (failure) { failed(failure, "That did not finish. Reload the page to check."); }
    finally { setBusy(false); }
  }

  if (!draft || !house || !location || !costs || !details || !street) return <p role={error ? "alert" : "status"} className={`text-sm ${error ? "text-red-900" : ""}`}>{error || "Loading your house…"}</p>;
  if (draft.state !== "draft") return <p className="text-sm">This house was removed and cannot be listed. <Link href="/landlord/properties" className="text-emerald-900 underline">My houses</Link></p>;

  const check = (...keys: string[]) => (status ? keys.every((key) => (status.checks.find((item) => item.key === key)?.status ?? "complete") === "complete") : null);
  const setH = (name: keyof HouseValues) => (value: string) => setHouse({ ...house, [name]: value });
  const setC = (values: Partial<CostValues>) => setCosts({ ...costs, ...values });
  const removed = status?.state === "removed";
  const listed = status?.state === "listed";
  const period = costs.period === "month" ? "months" : "years";
  const lockedArea = !location.can_update || busy || removed;
  const openIds = new Set(areas?.map((area) => area.id));

  // Red outlines show for a box the owner has left, or for every box once they try to list.
  const problems = findProblems(house, costs, details, areaIsOpen(), shortCosts);
  const shown = new Map(problems.filter((problem) => showAll || touched.has(problem.field)).map((problem) => [problem.field, problem.message]));
  const box = (field: string, layout = "mt-1 px-3 py-2.5") => `w-full rounded-lg border bg-white disabled:bg-stone-50 ${layout} ${shown.has(field) ? "border-red-600 ring-1 ring-red-600" : "border-stone-300"}`;
  const described = (field: string, hint?: string) => {
    const ids = [shown.has(field) ? `${field}-error` : "", hint ?? ""].filter(Boolean).join(" ");
    return { "aria-invalid": shown.has(field) || undefined, "aria-describedby": ids || undefined };
  };
  const note = (field: string) => shown.has(field) ? <p id={`${field}-error`} className="mt-1 text-xs font-medium text-red-700">{shown.get(field)}</p> : null;
  const sectionsWithProblems = new Set(problems.map((problem) => problem.section));
  // The server's list goes away part by part as the owner fixes each part on the page.
  const stillMissing = missing.filter((item) => {
    const section = SECTION_OF[item.key];
    if (!section || section === "photos" || (section === "rent" && !shortCosts)) return true;
    return sectionsWithProblems.has(section);
  });
  const photosBad = showAll && check("photos") === false;
  // Decision 240: one line at the top says how far along the owner is and jumps to the next part.
  const parts: [string, string, boolean | null][] = [["house", "The house", check("property_details")], ["area", "Area", check("area", "coverage")], ["rent", "Rent and charges", check("costs")], ["photos", "Photos", check("photos")], ["amenities", "What the house has", check("amenities")]];
  const partsDone = parts.filter((part) => part[2] === true).length;
  const nextPart = parts.find((part) => part[2] !== true);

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
      {status.published && <div className="mt-3 flex flex-wrap items-center gap-3">
        {/* Decision 242: owners bring renters in by sharing the public page on WhatsApp. */}
        <a href={ownerShare(id, "https://dwellground.com")} onClick={(event) => { event.currentTarget.href = ownerShare(id, window.location.origin); }} target="_blank" rel="noopener noreferrer" className="rounded-lg bg-emerald-800 px-3 py-2 font-medium text-white">Share on WhatsApp</a>
        <Link href={`/listings/${id}`} className="text-emerald-900 underline">See it as renters do</Link>
      </div>}
    </section>}
    {status && !removed && !(listed && status.published) && <section aria-label="Your progress" data-testid="listing-progress" className="mt-3 rounded-xl border border-stone-200 bg-white p-3 text-sm">
      <p><span className="font-semibold">{partsDone} of {parts.length} parts done</span>{nextPart ? <> · Next: <a href={`#${nextPart[0]}`} className="font-medium text-orange-800 underline">{nextPart[1]}</a></> : " · Tap the button at the bottom to list it."}</p>
      <progress value={partsDone} max={parts.length} aria-label="Parts done" className="mt-2 block h-2 w-full accent-orange-700" />
    </section>}
    {removed && <p className="mt-3 rounded-xl bg-red-50 p-3 text-sm text-red-950">DWELLGROUND removed this listing. Contact support if you think this is a mistake.</p>}

    <form noValidate onSubmit={(event) => { event.preventDefault(); void submit(true); }} onBlur={(event) => { const field = event.target.id; if (field && !touched.has(field)) setTouched(new Set(touched).add(field)); }} className="mt-3 space-y-3" aria-busy={busy}>
      <fieldset disabled={busy || removed} className="contents">
        <Section id="house" number={1} title="The house" done={check("property_details")} colour="bg-orange-600">
          <Choice name="property_type" legend="Type" options={TYPES} value={house.property_type} onChange={setH("property_type")} field="house-type" error={shown.get("house-type")} />
          <div className="grid grid-cols-2 gap-3">
            <div><label htmlFor="house-bedrooms" className="block font-medium">Bedrooms</label><input id="house-bedrooms" type="number" inputMode="numeric" min={0} max={50} value={house.bedrooms} onChange={(event) => setH("bedrooms")(event.target.value)} className={box("house-bedrooms")} {...described("house-bedrooms")} />{note("house-bedrooms")}</div>
            <div><label htmlFor="house-bathrooms" className="block font-medium">Bathrooms</label><input id="house-bathrooms" type="number" inputMode="numeric" min={0} max={50} value={house.bathrooms} onChange={(event) => setH("bathrooms")(event.target.value)} className={box("house-bathrooms")} {...described("house-bathrooms")} />{note("house-bathrooms")}</div>
          </div>
          <Choice name="furnishing" legend="Furnishing" options={FURNISHING} value={house.furnishing} onChange={setH("furnishing")} field="house-furnishing" error={shown.get("house-furnishing")} />
          <div><label htmlFor="house-description" className="block font-medium">About the house <span className="font-normal text-stone-600">(optional)</span></label><textarea id="house-description" rows={3} maxLength={2000} value={house.description} onChange={(event) => setH("description")(event.target.value)} placeholder="For example: newly painted, tiled floors, prepaid meter" className={box("house-description")} {...described("house-description", "house-about-hint")} />{note("house-description")}</div>
          <div><label htmlFor="house-area" className="block font-medium">Street name or nearby landmark</label><input id="house-area" maxLength={200} value={house.area_description} onChange={(event) => setH("area_description")(event.target.value)} placeholder="For example: 3rd Avenue, near the market" className={box("house-area")} {...described("house-area", "house-about-hint")} />{note("house-area")}
            <p id="house-about-hint" className="mt-1 text-xs text-stone-600">Renters see these two answers. Do not write your phone number or house number.</p></div>
          <div><label htmlFor="house-address" className="block font-medium">Exact address (private)</label><textarea id="house-address" rows={2} maxLength={500} autoComplete="off" value={house.private_address} onChange={(event) => setH("private_address")(event.target.value)} className={box("house-address")} {...described("house-address", "house-address-hint")} />{note("house-address")}
            <p id="house-address-hint" className="mt-1 text-xs text-stone-600">Only shown to a renter after you agree a viewing.</p></div>
        </Section>

        <Section id="area" number={2} title="Area" done={check("area", "coverage")} colour="bg-sky-600">
          {areas === null ? <p role="status">Loading areas…</p> : areas.length === 0 ? <p>DWELLGROUND is not open in any area yet. Please check back soon.</p> : <div id="area-choice"><fieldset disabled={lockedArea} aria-describedby={shown.has("area-choice") ? "area-choice-error" : undefined} className={shown.has("area-choice") ? "rounded-xl ring-2 ring-red-600 ring-offset-4" : ""}>
            <legend className="font-medium">Tap the area the house is in</legend>
            <div className="mt-1 grid grid-cols-2 gap-2">{areas.map((area) => <label key={area.id} className="cursor-pointer">
              <input type="radio" name="area" value={area.id} checked={location.node_id === area.id} onChange={() => void chooseArea(area.id)} className="peer sr-only" />
              <span className="block rounded-xl border-2 border-sky-200 bg-sky-50 px-3 py-3 text-center font-semibold text-sky-950 peer-checked:border-sky-700 peer-checked:bg-sky-700 peer-checked:text-white peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-disabled:opacity-60">{area.label}</span>
            </label>)}</div>
          </fieldset>{shown.has("area-choice") && <p id="area-choice-error" className="mt-2 text-xs font-medium text-red-700">{shown.get("area-choice")}</p>}</div>}
          {location.node_id && areas && !openIds.has(location.node_id) && <p>Saved area: <strong>{areaLabel ?? "Unknown"}</strong> (not open yet). Tap an open area above.</p>}
          <p className="text-xs text-stone-600">Your area is not listed? We are opening more areas soon.</p>
        </Section>

        <Section id="rent" number={3} title="Rent and charges" done={check("costs")} colour="bg-violet-600">
          {!shortCosts ? <p className="rounded-lg bg-stone-50 p-3">This house has detailed charges. <Link href={`/landlord/properties/${id}/costs`} className="text-emerald-900 underline">Edit rent and charges</Link></p> : <>
            <div className="grid grid-cols-[1fr_auto] gap-3">
              <div><label htmlFor="rent-amount" className="block font-medium">Rent (₦)</label><input id="rent-amount" inputMode="numeric" value={costs.rent} onChange={(event) => setC({ rent: event.target.value })} placeholder="For example: 1500000" className={box("rent-amount")} {...described("rent-amount")} />{note("rent-amount")}</div>
              <div><label htmlFor="rent-period" className="block font-medium">Per</label><select id="rent-period" value={costs.period} onChange={(event) => setC({ period: event.target.value })} className={box("rent-period")}><option value="year">Year</option><option value="month">Month</option></select></div>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div><label htmlFor="rent-upfront" className="block font-medium">{period === "years" ? "Years" : "Months"} paid at once</label><input id="rent-upfront" type="number" inputMode="numeric" min={1} max={24} value={costs.upfront} onChange={(event) => setC({ upfront: event.target.value })} className={box("rent-upfront")} {...described("rent-upfront")} />{note("rent-upfront")}</div>
              <div><label htmlFor="rent-from" className="block font-medium">Free from</label><input id="rent-from" type="date" value={costs.from} onChange={(event) => setC({ from: event.target.value })} className={box("rent-from")} {...described("rent-from")} />{note("rent-from")}</div>
            </div>
            <p className="rounded-lg bg-violet-50 p-2 text-xs text-violet-950">Other charges a renter pays before moving in. Type <strong>0</strong> if there is none. Agency fee is always ₦0.</p>
            {STANDARD.map(({ category, purpose, refundable }) => {
              const amount = costs.amounts[category] ?? "";
              const paid = amount.trim() !== "" && amount.trim() !== "0";
              return <div key={category}>
                <div className="grid grid-cols-[1fr_8rem] items-center gap-3">
                  <label htmlFor={`charge-${category}`} className="font-medium">{purpose} (₦)</label>
                  <input id={`charge-${category}`} inputMode="numeric" value={amount} onChange={(event) => setC({ amounts: { ...costs.amounts, [category]: event.target.value } })} className={box(`charge-${category}`, "px-3 py-2.5")} {...described(`charge-${category}`)} />
                </div>
                {shown.has(`charge-${category}`) && <p id={`charge-${category}-error`} className="mt-1 text-right text-xs font-medium text-red-700">{shown.get(`charge-${category}`)}</p>}
                {paid && !refundable && <div className="mt-1 grid grid-cols-[1fr_8rem] items-center gap-3"><label htmlFor={`often-${category}`} className="text-xs text-stone-700">How often</label>
                  <select id={`often-${category}`} value={costs.frequencies[category]} onChange={(event) => setC({ frequencies: { ...costs.frequencies, [category]: event.target.value } })} className="rounded-lg border border-stone-300 bg-white px-2 py-1.5 text-sm"><option value="once">Once</option><option value="yearly">Every year</option><option value="monthly">Every month</option></select></div>}
                {paid && refundable && <div className="mt-1"><label htmlFor={`refund-${category}`} className="text-xs text-stone-700">When is it returned?</label>
                  <input id={`refund-${category}`} maxLength={500} value={costs.refunds[category] ?? RETURNED} onChange={(event) => setC({ refunds: { ...costs.refunds, [category]: event.target.value } })} className={box(`refund-${category}`, "mt-1 px-3 py-1.5 text-xs")} {...described(`refund-${category}`)} />{note(`refund-${category}`)}</div>}
              </div>;
            })}
            <Choice name="other-charges" legend="Any other charge?" options={[["no", "No"], ["yes", "Yes"]]} value={costs.other} onChange={(value) => setC({ other: value as CostValues["other"] })} small field="other-charges" error={shown.get("other-charges")} />
            {costs.other === "yes" && <div className="grid grid-cols-[1fr_8rem] gap-3">
              <div><label htmlFor="other-name" className="block text-xs font-medium">What is it for?</label><input id="other-name" maxLength={100} value={costs.otherName} onChange={(event) => setC({ otherName: event.target.value })} className={box("other-name")} {...described("other-name")} />{note("other-name")}</div>
              <div><label htmlFor="other-amount" className="block text-xs font-medium">Amount (₦)</label><input id="other-amount" inputMode="numeric" value={costs.otherAmount} onChange={(event) => setC({ otherAmount: event.target.value })} className={box("other-amount")} {...described("other-amount")} />{note("other-amount")}</div>
            </div>}
          </>}
        </Section>
      </fieldset>

      <Section id="photos" number={4} title="Photos" done={check("photos")} colour="bg-sky-700">
        <ListingPhotos propertyId={propertyId} disabled={busy || Boolean(removed)} onChanged={refreshStatus} onSay={say} invalid={photosBad} />
      </Section>

      <fieldset disabled={busy || removed} className="contents">
        <Section id="amenities" number={5} title="What the house has" done={check("amenities")} colour="bg-teal-600">
          <div className="space-y-3">{AMENITIES.map(([name, label]) => <Choice key={name} small name={name} legend={label} options={[["present", "Yes"], ["absent", "No"]]} value={details[name]} onChange={(value) => setDetails({ ...details, [name]: value as Amenity })} field={`amenity-${name}`} error={shown.get(`amenity-${name}`)} />)}</div>
          <p className="pt-1 font-medium">How renters can reach you</p>
          <div className="space-y-3">{SHARING.map(([name, label]) => <Choice key={name} small name={name} legend={label} options={[["yes", "Yes"], ["no", "No"]]} value={details[name] === null ? "" : details[name] ? "yes" : "no"} onChange={(value) => setDetails({ ...details, [name]: value === "yes" })} field={`amenity-${name}`} error={shown.get(`amenity-${name}`)} />)}</div>
          <p className="text-xs text-stone-600">Renters can always message you in the app for free.</p>
        </Section>

        {/* SRS-A-004: optional; renters who viewed the house can say whether each answer was right. */}
        <Section id="street" number={6} title="Your street (optional)" done={null} colour="bg-stone-600">
          <p id="street-hint" className="text-xs text-stone-600">Renters see these answers marked &quot;The owner says&quot;. Renters who view the house can say if they are right.</p>
          {QUESTIONS.map(({ fact, question, options }) => <div key={fact}>
            <Choice name={`street-${fact}`} legend={question} options={[...options.map(([value, label]) => [value, label] as const), ["unknown", "Not sure"] as const]} value={street[fact]} onChange={(value) => setStreet({ ...street, [fact]: value })} field={`street-${fact}`} />
            {street.disputed.includes(fact) && <p className="mt-1 rounded-lg bg-amber-50 px-2 py-1 text-xs text-amber-950">A renter who viewed the house said this was not right. Please check it.</p>}
            {(street.agreed[fact] ?? 0) > 0 && <p className="mt-1 text-xs text-emerald-900">{street.agreed[fact] === 1 ? "1 renter who viewed agreed." : `${street.agreed[fact]} renters who viewed agreed.`}</p>}
          </div>)}
          <p className="text-xs text-stone-600">Changing an answer removes the renters&apos; agreements for it.</p>
        </Section>
      </fieldset>

      {stillMissing.length > 0 && <section role="alert" aria-label="Still to do" className="rounded-xl bg-amber-50 p-3 text-sm text-amber-950">
        <p className="font-semibold">Almost there. Please finish:</p>
        <ul className="mt-1 space-y-1">{stillMissing.map((item) => <li key={item.key}>
          {SECTION_OF[item.key] ? <a href={`#${SECTION_OF[item.key]}`} className="underline">{item.label}</a> : ELSEWHERE[item.key] ? <Link href={elsewhere(item.key, propertyId)} className="underline">{item.label}</Link> : item.label}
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

    <div role="status" aria-live="polite" className="pointer-events-none fixed inset-x-0 bottom-[calc(4.5rem+env(safe-area-inset-bottom))] z-50 flex justify-center px-4">
      {toast && <p key={toast.at} className={`flex max-w-sm items-center gap-2 rounded-xl px-4 py-3 text-sm font-medium text-white shadow-lg ${toast.bad ? "bg-red-800" : "bg-emerald-900"}`}>
        <span aria-hidden="true">{toast.bad ? "!" : "✓"}</span>{toast.text}
      </p>}
    </div>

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
