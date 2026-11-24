import { AuthFrame } from "@/features/auth/auth-frame";
import { OwnerListingView } from "@/features/property/owner-listing-view";

export const dynamic = "force-dynamic";

export default async function PublishPage({ params }: { params: Promise<{ propertyId: string }> }) {
  const { propertyId } = await params;
  return <AuthFrame><OwnerListingView propertyId={propertyId} /></AuthFrame>;
}
