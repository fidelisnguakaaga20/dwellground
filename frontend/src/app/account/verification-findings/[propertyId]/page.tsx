import { AuthFrame } from "@/features/auth/auth-frame";
import { VerificationFindingsView } from "@/features/property/verification-findings-view";

export const dynamic = "force-dynamic";

export default async function VerificationFindingsPage({ params }: { params: Promise<{ propertyId: string }> }) {
  const { propertyId } = await params;
  return <AuthFrame><VerificationFindingsView propertyId={propertyId} /></AuthFrame>;
}
