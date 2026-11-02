export const categories = { road_access: "Road access", transport: "Transport options", commuting: "Commuting notes", amenities: "Markets and amenities", water: "Water arrangements", electricity: "Electricity observations", drainage: "Drainage concerns" } as const;
export const sources = { founder: "Founder observation", reporter: "Field reporter", landlord: "Landlord", resident: "Resident", published_source: "Published source" } as const;
export const methods = { site_visit: "Site visit", phone_call: "Phone call", document_review: "Document review", journey_observation: "Journey observation", published_source: "Published source" } as const;
export const scopes = { whole_area: "Whole area", part_of_area: "Part of the area", main_road: "Main road" } as const;
export const reasons = { unsupported_source: "Source does not support the note", outside_scope: "Outside the stated area or category", not_specific: "Not specific enough", unsupported_claim: "Unsupported claim", personal_details: "Contains personal details" } as const;
export const states = { pending: "Awaiting review", approved: "Approved", rejected: "Rejected", withdrawn: "Withdrawn", replaced: "Replaced by a correction", retracted: "Removed from public pages" } as const;
export const correctionReasons = { incorrect: "The information is incorrect", outdated: "The information is out of date", wrong_place: "It describes a different place", personal_details: "It contains personal details", unsupported_claim: "It claims more than was observed" } as const;
export const correctionStates = { pending: "Received", under_review: "Under review", upheld: "Upheld", dismissed: "Dismissed", superseded: "Closed: the note has changed" } as const;
export const dismissals = { not_supported: "The request could not be supported", already_addressed: "Already addressed", not_relevant: "Not relevant to this note" } as const;
export const disputes = { undisputed: "Undisputed", under_review: "Under review", disputed: "Disputed" } as const;
export const corroborations = { one_source: "One source", multiple_independent_sources: "Multiple independent sources" } as const;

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
export type Candidate = { id: string; body: string; source_type: Source; observed_on: string };
export type QueueItem = Observation & { candidates: Candidate[] };
export type QueuePage = { items: QueueItem[]; page: number; has_more: boolean };
export type Assignment = { id: string; assignee_id: string; node_id: string; place: string; category: Category; replaces_id: string | null; replaces_body: string | null; due_on: string; overdue: boolean; state: "open" | "completed" | "cancelled"; version: number };
export type AssignmentPage = { items: Assignment[]; page: number; has_more: boolean };
export type CorrectionReason = keyof typeof correctionReasons;
export type Dismissal = keyof typeof dismissals;
export type OwnCorrection = { id: string; observation_id: string; place: string; category: Category; reason: CorrectionReason; body: string; state: keyof typeof correctionStates; dismissal_reason: Dismissal | null; created_at: string };
export type StaffCorrection = { id: string; observation_id: string; node_id: string; place: string; category: Category; note: string; reason: CorrectionReason; body: string; state: keyof typeof correctionStates; version: number; created_at: string };

export function formatDate(value: string) {
  return new Intl.DateTimeFormat("en-NG", { timeZone: "UTC", day: "numeric", month: "long", year: "numeric" }).format(new Date(`${value}T00:00:00Z`));
}
