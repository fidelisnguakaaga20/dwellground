// Decision 215: the short rent form. Each common charge gets one amount box, where 0 means
// "no such charge", so nothing unknown ever becomes zero by itself (F08). Offers saved with
// details this short form cannot show are left alone and edited on the full costs page.
import { parseNaira } from "@/lib/money";

export type Charge = {
  category: string; purpose: string; amount_kobo: number | null; currency: "NGN"; mandatory: boolean;
  refundability: string | null; refund_conditions: string | null; frequency: string | null;
  due_before_move_in_kobo: number | null; receiving_party: string | null; payment_conditions: string | null;
};
export type Offer = {
  version: number; state: "draft" | "archived"; rent_amount_kobo: number | null; rent_period: string | null;
  upfront_periods: number | null; available_from: string | null; no_other_mandatory_charges: boolean | null;
  charges: Charge[]; costs: { complete: boolean; issues: string[]; total_mandatory_move_in_kobo: number | null };
};

export const STANDARD = [
  { category: "caution_deposit", purpose: "Caution deposit", refundable: true, frequency: "once" },
  { category: "service", purpose: "Service charge", refundable: false, frequency: "yearly" },
  { category: "agreement", purpose: "Agreement fee", refundable: false, frequency: "once" },
  { category: "estate", purpose: "Estate charge", refundable: false, frequency: "yearly" },
  { category: "utility_deposit", purpose: "Utility deposit", refundable: true, frequency: "once" },
] as const;
export const RETURNED = "Returned when the tenant moves out, minus the cost of any damage.";
const PAYEE = "Landlord";
const NONE = "Not applicable";

export type CostValues = {
  rent: string; period: string; upfront: string; from: string;
  amounts: Record<string, string>; refunds: Record<string, string>; frequencies: Record<string, string>;
  other: "" | "no" | "yes"; otherName: string; otherAmount: string;
};

/** Whole naira without ".00", so the box shows what the owner typed. */
export function nairaBox(kobo: number | null | undefined): string {
  if (kobo === null || kobo === undefined) return "";
  return kobo % 100 === 0 ? String(kobo / 100) : (kobo / 100).toFixed(2);
}

/** Naira from a box; commas and spaces are allowed for readability. */
export function kobo(text: string): number | null {
  try { return parseNaira(text.replace(/[,\s]/g, "")); }
  catch { throw new Error("Amounts must be numbers only, for example 1500000."); }
}

/** Like kobo(), but undefined instead of an error when the box is not a number. */
export function koboOrBad(text: string): number | null | undefined {
  try { return kobo(text); } catch { return undefined; }
}

function today(): string {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
}

/** Whether the saved offer fits this short form exactly; if not it is never overwritten here. */
export function fitsShortForm(offer: Offer | null): boolean {
  if (!offer) return true;
  const seen = new Set<string>();
  for (const charge of offer.charges) {
    if (seen.has(charge.category) || !charge.mandatory || charge.payment_conditions) return false;
    seen.add(charge.category);
    if (charge.amount_kobo !== charge.due_before_move_in_kobo) return false;
    if (charge.receiving_party !== null && ![PAYEE, NONE].includes(charge.receiving_party)) return false;
  }
  return true;
}

export function costValues(offer: Offer | null): CostValues {
  const find = (category: string) => offer?.charges.find((charge) => charge.category === category);
  const other = find("other");
  return {
    rent: nairaBox(offer?.rent_amount_kobo), period: offer?.rent_period ?? "year",
    upfront: offer?.upfront_periods == null ? "1" : String(offer.upfront_periods),
    from: offer?.available_from ?? today(),
    amounts: Object.fromEntries(STANDARD.map(({ category }) => [category, nairaBox(find(category)?.amount_kobo)])),
    refunds: Object.fromEntries(STANDARD.map(({ category }) => [category, find(category)?.refund_conditions ?? RETURNED])),
    frequencies: Object.fromEntries(STANDARD.map(({ category, frequency }) => [category, find(category)?.frequency ?? frequency])),
    other: offer?.no_other_mandatory_charges == null ? (offer ? "" : "no") : offer.no_other_mandatory_charges ? "no" : "yes",
    otherName: other?.purpose ?? "", otherAmount: nairaBox(other?.amount_kobo),
  };
}

function charge(category: string, purpose: string, amount: number | null, refundable: boolean, frequency: string, refund: string): Charge {
  const free = amount === 0;
  return {
    category, purpose, amount_kobo: amount, currency: "NGN", mandatory: true,
    refundability: amount === null ? null : refundable && !free ? "refundable" : "non_refundable",
    refund_conditions: refundable && !free ? refund.trim() || null : null,
    frequency: amount === null ? null : free ? "once" : frequency,
    due_before_move_in_kobo: amount, receiving_party: amount === null ? null : free ? NONE : PAYEE,
    payment_conditions: null,
  };
}

/** The rental-offer body; throws a plain message when an amount is not a number. */
export function offerBody(values: CostValues, version: number) {
  const charges = STANDARD.map(({ category, purpose, refundable }) =>
    charge(category, purpose, kobo(values.amounts[category] ?? ""), refundable, values.frequencies[category], values.refunds[category] ?? ""));
  if (values.other === "yes" && values.otherName.trim().length >= 2) {
    charges.push(charge("other", values.otherName.trim(), kobo(values.otherAmount), false, "once", ""));
  }
  return {
    expected_version: version, currency: "NGN", rent_amount_kobo: kobo(values.rent), rent_period: values.period || null,
    upfront_periods: values.upfront === "" ? null : Number(values.upfront), available_from: values.from || null,
    no_other_mandatory_charges: values.other === "" ? null : values.other === "no", charges,
  };
}
