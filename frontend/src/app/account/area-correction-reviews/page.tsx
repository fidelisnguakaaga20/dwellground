import { AuthFrame } from "@/features/auth/auth-frame";
import { CorrectionReviewView } from "@/features/area/correction-review-view";

export const dynamic = "force-dynamic";

export default function Page() { return <AuthFrame><CorrectionReviewView /></AuthFrame>; }
