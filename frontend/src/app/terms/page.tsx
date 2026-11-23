import { AuthFrame } from "@/features/auth/auth-frame";
import { TermsOfUse } from "@/features/privacy/terms";

export const dynamic = "force-dynamic";

export default function TermsPage() {
  return <AuthFrame><TermsOfUse /></AuthFrame>;
}
