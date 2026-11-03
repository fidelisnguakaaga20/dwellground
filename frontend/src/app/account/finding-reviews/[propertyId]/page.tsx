import { AuthFrame } from "@/features/auth/auth-frame";
import { FindingReviewView } from "@/features/property/finding-review-view";

export const dynamic = "force-dynamic";

export default async function FindingReviewPage({ params }: { params: Promise<{ propertyId: string }> }) {
  const { propertyId } = await params;
  return <AuthFrame><FindingReviewView propertyId={propertyId} /></AuthFrame>;
}
