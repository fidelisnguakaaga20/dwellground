import { AuthFrame } from "@/features/auth/auth-frame";
import { ListingDetailsView } from "@/features/property/listing-details-view";

export const dynamic = "force-dynamic";

export default async function DetailsPage({ params }: { params: Promise<{ propertyId: string }> }) {
  const { propertyId } = await params;
  return <AuthFrame><ListingDetailsView propertyId={propertyId} /></AuthFrame>;
}
