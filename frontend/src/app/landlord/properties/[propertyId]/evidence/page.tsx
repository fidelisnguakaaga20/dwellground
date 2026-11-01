import { AuthFrame } from "@/features/auth/auth-frame";
import { EvidencePolicyView } from "@/features/property/evidence-policy-view";

export const dynamic = "force-dynamic";

export default async function EvidencePage({ params }: { params: Promise<{ propertyId: string }> }) {
  const { propertyId } = await params;
  return <AuthFrame><EvidencePolicyView propertyId={propertyId} /></AuthFrame>;
}
