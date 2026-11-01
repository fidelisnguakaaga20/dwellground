import { AuthFrame } from "@/features/auth/auth-frame";
import { PhoneVerificationView } from "@/features/auth/phone-verification-view";

export const dynamic = "force-dynamic";

export default function VerifyPhone() {
  return <AuthFrame><PhoneVerificationView /></AuthFrame>;
}
