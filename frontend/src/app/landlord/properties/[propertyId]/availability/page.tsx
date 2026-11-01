import { AuthFrame } from "@/features/auth/auth-frame";
import { RentalAvailabilityView } from "@/features/property/rental-availability-view";

export const dynamic = "force-dynamic";

export default async function AvailabilityPage({ params }: { params: Promise<{ propertyId: string }> }) {
  const { propertyId } = await params;
  return <AuthFrame><RentalAvailabilityView propertyId={propertyId} /></AuthFrame>;
}
