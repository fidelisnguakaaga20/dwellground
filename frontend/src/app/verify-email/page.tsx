import { AuthFrame } from "@/features/auth/auth-frame";
import { RecoveryForm } from "@/features/auth/recovery-form";

export const dynamic = "force-dynamic";

export default function VerifyEmail() {
  return <AuthFrame><RecoveryForm mode="verify" /></AuthFrame>;
}
