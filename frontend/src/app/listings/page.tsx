import { FILTERS, type Query } from "@/features/listing/filters";
import { ListingList } from "@/features/listing/public-listings";

export const dynamic = "force-dynamic";

export default async function ListingsPage({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const values = await searchParams;
  const query: Query = {};
  for (const name of [...FILTERS, "page"] as const) {
    const value = values[name];
    if (typeof value === "string" && value) query[name] = value;
  }
  return <ListingList query={query} />;
}
