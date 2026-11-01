export const categories = { road_access: "Road access", transport: "Transport options", commuting: "Commuting notes", amenities: "Markets and amenities", water: "Water arrangements", electricity: "Electricity observations", drainage: "Drainage concerns" } as const;
export const sources = { founder: "Founder observation", reporter: "Field reporter", landlord: "Landlord", resident: "Resident", published_source: "Published source" } as const;
export const methods = { site_visit: "Site visit", phone_call: "Phone call", document_review: "Document review", journey_observation: "Journey observation", published_source: "Published source" } as const;
export const scopes = { whole_area: "Whole area", part_of_area: "Part of the area", main_road: "Main road" } as const;
export const reasons = { unsupported_source: "Source does not support the note", outside_scope: "Outside the stated area or category", not_specific: "Not specific enough", unsupported_claim: "Unsupported claim", personal_details: "Contains personal details" } as const;
export const states = { pending: "Awaiting review", approved: "Approved", rejected: "Rejected", withdrawn: "Withdrawn", replaced: "Replaced by a correction" } as const;

export type Category = keyof typeof categories;
export type Source = keyof typeof sources;
export type Method = keyof typeof methods;
export type Scope = keyof typeof scopes;
export type Reason = keyof typeof reasons;
export type Observation = {
  id: string; node_id: string; place: string; category: Category; source_type: Source; method: Method; scope: Scope; body: string;
  observed_on: string; review_due_on: string; state: keyof typeof states; version: number;
  decision_reason: Reason | null; replaces_id: string | null; created_at: string;
};
export type ObservationPage = { items: Observation[]; page: number; has_more: boolean };

export function formatDate(value: string) {
  return new Intl.DateTimeFormat("en-NG", { timeZone: "UTC", day: "numeric", month: "long", year: "numeric" }).format(new Date(`${value}T00:00:00Z`));
}
