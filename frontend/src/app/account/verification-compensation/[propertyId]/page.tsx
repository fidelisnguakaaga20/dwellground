import { AuthFrame } from "@/features/auth/auth-frame";
import { CompensationView } from "@/features/property/compensation-view";

export const dynamic = "force-dynamic";

export default async function CompensationPage({ params }: { params: Promise<{ propertyId: string }> }) {
  const { propertyId } = await params;
  return <AuthFrame><CompensationView propertyId={propertyId} /></AuthFrame>;
}
