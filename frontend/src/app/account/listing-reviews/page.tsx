import { AuthFrame } from "@/features/auth/auth-frame";
import { ListingTriageView } from "@/features/property/listing-triage-view";

export const dynamic = "force-dynamic";

export default function ListingReviewsPage() {
  return <AuthFrame><ListingTriageView /></AuthFrame>;
}
