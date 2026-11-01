import { AuthFrame } from "@/features/auth/auth-frame";
import { LocationView } from "@/features/property/location-view";

export const dynamic = "force-dynamic";

export default async function PropertyLocationPage({ params }: { params: Promise<{ propertyId: string }> }) {
  const { propertyId } = await params;
  return <AuthFrame><LocationView propertyId={propertyId} /></AuthFrame>;
}
