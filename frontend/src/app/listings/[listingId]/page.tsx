import { ListingDetail } from "@/features/listing/public-listings";

export const dynamic = "force-dynamic";

export default async function ListingPage({ params }: { params: Promise<{ listingId: string }> }) {
  const { listingId } = await params;
  return <ListingDetail listingId={listingId} />;
}
