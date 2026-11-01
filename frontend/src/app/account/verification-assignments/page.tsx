import { AuthFrame } from "@/features/auth/auth-frame";
import { VerificationAssignmentsView } from "@/features/property/verification-assignments-view";

export const dynamic = "force-dynamic";

export default function VerificationAssignmentsPage() {
  return <AuthFrame><VerificationAssignmentsView /></AuthFrame>;
}
