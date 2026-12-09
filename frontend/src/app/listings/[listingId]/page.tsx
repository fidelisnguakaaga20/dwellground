import { ListingDetail } from "@/features/listing/listing-detail";
import type { Listing } from "@/features/listing/public-listings";
import { publicFirstRead } from "@/lib/public-first-read";

export const dynamic = "force-dynamic";

export default async function ListingPage({ params }: { params: Promise<{ listingId: string }> }) {
  const { listingId } = await params;
  const initial = await publicFirstRead<Listing>(`/listings/${encodeURIComponent(listingId)}`);
  return <ListingDetail key={listingId} listingId={listingId} initial={initial} />;
}
