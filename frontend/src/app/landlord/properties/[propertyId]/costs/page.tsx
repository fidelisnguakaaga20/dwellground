import { AuthFrame } from "@/features/auth/auth-frame";
import { RentalCostsView } from "@/features/property/rental-costs-view";

export const dynamic = "force-dynamic";

export default async function RentalCosts({ params }: { params: Promise<{ propertyId: string }> }) {
  const { propertyId } = await params;
  return <AuthFrame><RentalCostsView propertyId={propertyId} /></AuthFrame>;
}
