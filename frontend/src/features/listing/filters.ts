// Shared by the server page and the client view; a "use client" module cannot export plain values to the server.
export const FILTERS = ["area", "property_type", "min_bedrooms", "furnishing", "max_annual_rent", "max_move_in", "available_by", "sort"] as const;

export type Query = Partial<Record<(typeof FILTERS)[number] | "page", string>>;
