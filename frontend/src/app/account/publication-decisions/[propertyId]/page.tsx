import { AuthFrame } from "@/features/auth/auth-frame";
import { PublicationDecisionView } from "@/features/property/publication-decision-view";

export const dynamic = "force-dynamic";

export default async function PublicationDecisionPage({ params }: { params: Promise<{ propertyId: string }> }) {
  const { propertyId } = await params;
  return <AuthFrame><PublicationDecisionView propertyId={propertyId} /></AuthFrame>;
}
