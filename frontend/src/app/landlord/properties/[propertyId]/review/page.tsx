import { AuthFrame } from "@/features/auth/auth-frame";
import { OwnerReviewView } from "@/features/property/owner-review-view";

export const dynamic = "force-dynamic";

export default async function ReviewPage({ params }: { params: Promise<{ propertyId: string }> }) {
  const { propertyId } = await params;
  return <AuthFrame><OwnerReviewView propertyId={propertyId} /></AuthFrame>;
}
