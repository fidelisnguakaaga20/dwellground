import { AuthFrame } from "@/features/auth/auth-frame";
import { FieldVisitView } from "@/features/property/field-visit-view";

export const dynamic = "force-dynamic";

export default async function OwnerFieldVisitPage({ params }: { params: Promise<{ propertyId: string }> }) {
  const { propertyId } = await params;
  return <AuthFrame><FieldVisitView propertyId={propertyId} ownerView /></AuthFrame>;
}
