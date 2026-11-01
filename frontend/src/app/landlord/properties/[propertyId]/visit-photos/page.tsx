import { AuthFrame } from "@/features/auth/auth-frame";
import { VisitPhotosView } from "@/features/property/visit-photos-view";
export const dynamic = "force-dynamic";
export default async function OwnerVisitPhotosPage({ params }: { params: Promise<{ propertyId: string }> }) {
  const { propertyId } = await params;
  return <AuthFrame><VisitPhotosView propertyId={propertyId} ownerView /></AuthFrame>;
}
