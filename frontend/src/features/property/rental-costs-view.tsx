"use client";

import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { AccountError, propertyMutation, propertyQuery } from "@/lib/auth-api";
import { formatNaira, nairaText, parseNaira } from "@/lib/money";

type Charge = { category: string; purpose: string; amount_kobo: number | null; currency: "NGN"; mandatory: boolean; refundability: string | null; refund_conditions: string | null; frequency: string | null; due_before_move_in_kobo: number | null; receiving_party: string | null; payment_conditions: string | null };
type EditCharge = Omit<Charge, "amount_kobo" | "due_before_move_in_kobo"> & { amount: string; upfront: string };
type Costs = { annual_equivalent_rent_kobo: number | null; required_upfront_rent_kobo: number | null; mandatory_non_rent_upfront_kobo: number | null; required_refundable_deposits_kobo: number | null; optional_upfront_kobo: number | null; total_mandatory_move_in_kobo: number | null; agency_charge_kobo: 0; complete: boolean; issues: string[] };
type Offer = { id: string; state: "draft" | "archived"; version: number; rent_amount_kobo: number | null; rent_period: string | null; upfront_periods: number | null; available_from: string | null; no_other_mandatory_charges: boolean | null; charges: Charge[]; costs: Costs };
type Parent = { label: string; state: "draft" | "archived" };
const categories: [string, string][] = [["caution_deposit", "Caution or security deposit"], ["service", "Service charge"], ["agreement", "Agreement charge"], ["estate", "Estate charge"], ["utility_deposit", "Utility deposit"], ["other", "Other named charge"]];
const input = "mt-2 w-full rounded-lg border border-stone-300 px-3 py-3 disabled:bg-stone-50";
function blank(category: string, purpose: string): EditCharge { return { category, purpose, amount: "", upfront: "", currency: "NGN", mandatory: true, refundability: null, refund_conditions: null, frequency: null, receiving_party: null, payment_conditions: null }; }
function defaults(): EditCharge[] { return categories.slice(0, 5).map(([category, purpose]) => blank(category, purpose)); }
function editCharge(charge: Charge): EditCharge { const { amount_kobo, due_before_move_in_kobo, ...rest } = charge; return { ...rest, amount: nairaText(amount_kobo), upfront: nairaText(due_before_move_in_kobo) }; }

export function RentalCostsView({ propertyId, embedded = false }: { propertyId: string; embedded?: boolean }) {
  const [parent, setParent] = useState<Parent | null>(null);
  const [offer, setOffer] = useState<Offer | null>(null);
  const [rent, setRent] = useState("");
  const [period, setPeriod] = useState("");
  const [upfrontPeriods, setUpfrontPeriods] = useState("");
  const [available, setAvailable] = useState("");
  const [others, setOthers] = useState("");
  const [charges, setCharges] = useState<EditCharge[]>(defaults);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(true);
  const generation = useRef(0);
  const path = `/${encodeURIComponent(propertyId)}`;

  function populate(value: Offer | null) {
    setOffer(value); setRent(nairaText(value?.rent_amount_kobo ?? null)); setPeriod(value?.rent_period ?? "");
    setUpfrontPeriods(value?.upfront_periods == null ? "" : String(value.upfront_periods)); setAvailable(value?.available_from ?? "");
    setOthers(value?.no_other_mandatory_charges == null ? "" : value.no_other_mandatory_charges ? "none" : "has");
    setCharges(value ? value.charges.map(editCharge) : defaults());
  }

  useEffect(() => {
    const controller = new AbortController();
    const clear = () => { generation.current++; setParent(null); setOffer(null); setRent(""); setPeriod(""); setUpfrontPeriods(""); setAvailable(""); setOthers(""); setCharges([]); setNotice(""); };
    const load = async () => {
      const current = generation.current;
      try {
        const [property, result] = await Promise.all([propertyQuery<Parent>(path, controller.signal), propertyQuery<{ offer: Offer | null }>(`${path}/rental-offer`, controller.signal)]);
        if (controller.signal.aborted || current !== generation.current) return;
        setParent(property); populate(result.offer); setError("");
      } catch (failure) {
        if (controller.signal.aborted || current !== generation.current) return;
        clear();
        if (failure instanceof AccountError && failure.status === 401) window.location.replace("/login");
        setError(failure instanceof Error ? failure.message : "Unable to load rental terms. Reload to try again.");
      } finally { if (!controller.signal.aborted) setBusy(false); }
    };
    const checkAccess = async () => {
      try {
        const property = await propertyQuery<Parent>(path, controller.signal);
        if (!controller.signal.aborted) { setParent(property); if (property.state === "archived") await load(); }
      } catch { if (!controller.signal.aborted) { clear(); setError("Access changed. Reload to check your account and draft."); } }
    };
    void load();
    window.addEventListener("pageshow", load); window.addEventListener("focus", checkAccess); window.addEventListener("pagehide", clear);
    return () => { controller.abort(); window.removeEventListener("pageshow", load); window.removeEventListener("focus", checkAccess); window.removeEventListener("pagehide", clear); };
  }, [path]);

  async function reload() {
    const current = generation.current;
    setBusy(true); setError(""); setNotice("");
    try {
      const [property, result] = await Promise.all([propertyQuery<Parent>(path), propertyQuery<{ offer: Offer | null }>(`${path}/rental-offer`)]);
      if (current === generation.current) { setParent(property); populate(result.offer); }
    } catch (failure) { setParent(null); populate(null); setError(failure instanceof Error ? failure.message : "Unable to reload."); }
    finally { setBusy(false); }
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError(""); setNotice("");
    const current = generation.current;
    try {
      const result = await propertyMutation<{ offer: Offer }>(`${path}/rental-offer`, {
        expected_version: offer?.version ?? 0, currency: "NGN", rent_amount_kobo: parseNaira(rent), rent_period: period || null,
        upfront_periods: upfrontPeriods === "" ? null : Number(upfrontPeriods), available_from: available || null,
        no_other_mandatory_charges: others === "" ? null : others === "none",
        charges: charges.map(({ amount, upfront, ...charge }) => ({ ...charge, amount_kobo: parseNaira(amount), due_before_move_in_kobo: parseNaira(upfront) })),
      });
      if (current !== generation.current) return;
      populate(result.offer); setNotice("Private rental terms saved. No offer is published.");
    } catch (failure) {
      if (current !== generation.current) return;
      if (failure instanceof AccountError && [401, 403, 404].includes(failure.status)) { setParent(null); populate(null); }
      setError(failure instanceof Error ? failure.message : "Unable to save. Reload to check the current version.");
    } finally { setBusy(false); }
  }

  function update(index: number, values: Partial<EditCharge>) { setCharges((previous) => previous.map((charge, position) => position === index ? { ...charge, ...values } : charge)); }
  const readOnly = parent?.state === "archived" || offer?.state === "archived";
  const costs = offer?.costs;
  return <>
    {!embedded && <><h1 className="text-2xl font-semibold">Rental terms and move-in costs</h1>
    <p className="mt-4 text-sm leading-relaxed">Private draft for {parent?.label ?? "your property"}. Rent, upfront rent and the total cash required are shown separately. Saving does not publish an offer or collect payment.</p></>}
    {error && <p role="alert" className="mt-4 text-sm text-red-900">{error}</p>}
    {notice && <p role="status" className="mt-4 text-sm text-emerald-900">{notice}</p>}
    <button disabled={busy} onClick={() => void reload()} className="mt-5 text-sm text-emerald-900 underline disabled:opacity-50">Reload saved costs</button>
    {!parent ? <p className="mt-5" role="status">{busy ? "Loading rental terms…" : "Rental terms unavailable."}</p> : <>
      {readOnly && <p className="mt-5 text-sm">Archived rental terms are retained privately and cannot be edited.</p>}
      <form onSubmit={(event) => void save(event)} className="mt-6 space-y-6" aria-busy={busy}>
        <fieldset disabled={busy || readOnly} className="space-y-5">
          <legend className="font-semibold">Rent terms (NGN)</legend>
          <div><label htmlFor="rental-rent" className="block text-sm font-medium">Rent amount (naira per period)</label><input id="rental-rent" inputMode="decimal" value={rent} onChange={(e) => setRent(e.target.value)} placeholder="Unknown" className={input} /></div>
          <div><label htmlFor="rental-period" className="block text-sm font-medium">Rent period</label><select id="rental-period" value={period} onChange={(e) => setPeriod(e.target.value)} className={input}><option value="">Unknown</option><option value="month">Month</option><option value="year">Year</option></select></div>
          <div><label htmlFor="rental-upfront" className="block text-sm font-medium">Required upfront periods</label><input id="rental-upfront" type="number" min={1} max={24} step={1} value={upfrontPeriods} onChange={(e) => setUpfrontPeriods(e.target.value)} placeholder="Unknown" className={input} /></div>
          <div><label htmlFor="rental-available" className="block text-sm font-medium">Available from</label><input id="rental-available" type="date" value={available} onChange={(e) => setAvailable(e.target.value)} className={input} /></div>
          <p className="rounded-lg bg-stone-50 p-3 text-sm">Agency charge: ₦0.00. Owner-direct offers cannot include an agency fee.</p>
          <div><label htmlFor="rental-others" className="block text-sm font-medium">Other mandatory charges</label><select id="rental-others" value={others} onChange={(e) => setOthers(e.target.value)} className={input}><option value="">Unknown</option><option value="none">No other mandatory charges</option><option value="has">Other mandatory charges exist; listed below</option></select></div>
          <p className="text-sm leading-relaxed">Blank amounts mean unknown. Use “No charge” to explicitly record zero. Amount due before move-in may be less than the full charge; explain the remaining payment.</p>
          {charges.map((charge, index) => <fieldset key={index} aria-label={`Charge ${index + 1}`} className="min-w-0 space-y-4 rounded-lg border border-stone-200 p-4">
            <legend className="px-1 text-sm font-semibold">Charge {index + 1}</legend>
            <div><label htmlFor={`category-${index}`} className="block text-sm">Category</label><select id={`category-${index}`} value={charge.category} onChange={(e) => update(index, { category: e.target.value })} className={input}>{categories.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></div>
            <div><label htmlFor={`purpose-${index}`} className="block text-sm">Purpose</label><input id={`purpose-${index}`} required minLength={2} maxLength={100} value={charge.purpose} onChange={(e) => update(index, { purpose: e.target.value })} className={input} /></div>
            <div><label htmlFor={`amount-${index}`} className="block text-sm">Full charge amount (naira)</label><input id={`amount-${index}`} inputMode="decimal" value={charge.amount} onChange={(e) => update(index, { amount: e.target.value })} placeholder="Unknown" className={input} /></div>
            <div><label htmlFor={`due-${index}`} className="block text-sm">Due before move-in (naira)</label><input id={`due-${index}`} inputMode="decimal" value={charge.upfront} onChange={(e) => update(index, { upfront: e.target.value })} placeholder="Unknown" className={input} /></div>
            <label className="flex items-center gap-3 text-sm"><input type="checkbox" checked={charge.mandatory} onChange={(e) => update(index, { mandatory: e.target.checked })} className="size-4" />Mandatory charge</label>
            <div><label htmlFor={`refund-${index}`} className="block text-sm">Refundability</label><select id={`refund-${index}`} value={charge.refundability ?? ""} onChange={(e) => update(index, { refundability: e.target.value || null })} className={input}><option value="">Unknown</option><option value="non_refundable">Non-refundable</option><option value="refundable">Refundable</option></select></div>
            <div><label htmlFor={`refund-conditions-${index}`} className="block text-sm">Refund conditions</label><input id={`refund-conditions-${index}`} maxLength={500} value={charge.refund_conditions ?? ""} onChange={(e) => update(index, { refund_conditions: e.target.value || null })} className={input} /></div>
            <div><label htmlFor={`frequency-${index}`} className="block text-sm">Frequency</label><select id={`frequency-${index}`} value={charge.frequency ?? ""} onChange={(e) => update(index, { frequency: e.target.value || null })} className={input}><option value="">Unknown</option><option value="once">Once</option><option value="monthly">Monthly</option><option value="yearly">Yearly</option></select></div>
            <div><label htmlFor={`recipient-${index}`} className="block text-sm">Receiving party</label><input id={`recipient-${index}`} maxLength={100} value={charge.receiving_party ?? ""} onChange={(e) => update(index, { receiving_party: e.target.value || null })} className={input} /></div>
            <div><label htmlFor={`payment-${index}`} className="block text-sm">Later payment conditions</label><input id={`payment-${index}`} maxLength={500} value={charge.payment_conditions ?? ""} onChange={(e) => update(index, { payment_conditions: e.target.value || null })} className={input} /></div>
            <div className="flex flex-wrap gap-4 text-sm"><button type="button" onClick={() => update(index, { amount: "0.00", upfront: "0.00", mandatory: true, refundability: "non_refundable", frequency: "once", receiving_party: "Not applicable", refund_conditions: null, payment_conditions: null })} className="text-emerald-900 underline">No charge</button><button type="button" onClick={() => setCharges((previous) => previous.filter((_, position) => position !== index))} className="text-red-900 underline">Remove charge</button></div>
          </fieldset>)}
          <button type="button" disabled={charges.length >= 20} onClick={() => setCharges((previous) => [...previous, blank("other", "")])} className="text-sm text-emerald-900 underline disabled:opacity-50">Add charge</button>
        </fieldset>
        {!readOnly && <button disabled={busy} className="rounded-lg bg-emerald-900 px-5 py-3 text-sm text-white disabled:opacity-50">{busy ? "Saving…" : "Save rental terms"}</button>}
      </form>
      {costs && <section aria-label="Saved move-in cost breakdown" className="mt-8 rounded-lg bg-stone-50 p-4">
        <h2 className="text-xl font-semibold">Saved cost breakdown</h2>
        <p className="mt-3 text-sm">These figures use the saved terms. Save edits to update them. Refundable deposits below are already included in the mandatory total.</p>
        <dl className="mt-5 space-y-4 break-words text-sm">{([
          ["Annual-equivalent rent", costs.annual_equivalent_rent_kobo], ["Required upfront rent", costs.required_upfront_rent_kobo],
          ["Mandatory non-rent upfront charges", costs.mandatory_non_rent_upfront_kobo], ["Included refundable deposits", costs.required_refundable_deposits_kobo],
          ["Optional upfront charges (excluded)", costs.optional_upfront_kobo], ["Agency charge", costs.agency_charge_kobo],
        ] as [string, number | null][]).map(([label, value]) => <div key={label}><dt>{label}</dt><dd className="mt-1 font-medium">{formatNaira(value)}</dd></div>)}</dl>
        <p className="mt-6 text-sm font-medium">Total mandatory move-in cost</p><p data-testid="mandatory-total" className="mt-2 break-words text-xl font-semibold">{costs.complete ? formatNaira(costs.total_mandatory_move_in_kobo) : "Not complete yet"}</p>
        {!costs.complete && <ul aria-label="Missing cost disclosures" className="mt-4 list-disc space-y-2 pl-5 text-sm">{costs.issues.map((issue, index) => <li key={index}>{issue}</li>)}</ul>}
        <p className="mt-5 text-sm">Cost completeness does not approve this offer for publication or verify the property.</p>
      </section>}
    </>}
    {!embedded && <><Link href="/landlord/properties" className="mt-8 inline-block text-sm text-emerald-900 underline">Back to my property drafts</Link>
    <Link href={`/landlord/properties/${encodeURIComponent(propertyId)}/availability`} className="mt-4 block text-sm text-emerald-900 underline">Rental availability</Link>
    <Link href={`/landlord/properties/${encodeURIComponent(propertyId)}/review`} className="mt-4 block text-sm text-emerald-900 underline">Review checklist</Link></>}
  </>;
}
