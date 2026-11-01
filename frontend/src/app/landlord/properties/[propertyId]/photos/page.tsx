import { AuthFrame } from "@/features/auth/auth-frame";
import { PropertyPhotosView } from "@/features/property/property-photos-view";

export const dynamic = "force-dynamic";

export default async function PropertyPhotos({ params }: { params: Promise<{ propertyId: string }> }) {
  const { propertyId } = await params;
  return <AuthFrame><PropertyPhotosView propertyId={propertyId} /></AuthFrame>;
}
