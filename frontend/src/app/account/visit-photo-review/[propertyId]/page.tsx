import { AuthFrame } from "@/features/auth/auth-frame";
import { EvidenceReviewView } from "@/features/property/evidence-review-view";

export const dynamic = "force-dynamic";

export default async function VisitPhotoReviewPage({ params }: { params: Promise<{ propertyId: string }> }) {
  const { propertyId } = await params;
  return <AuthFrame><EvidenceReviewView propertyId={propertyId} visitPhotos /></AuthFrame>;
}
