import { AuthFrame } from "@/features/auth/auth-frame";
import { ObservationReviewView } from "@/features/area/observation-review-view";

export const dynamic = "force-dynamic";

export default function AreaReviewsPage() { return <AuthFrame><ObservationReviewView /></AuthFrame>; }
