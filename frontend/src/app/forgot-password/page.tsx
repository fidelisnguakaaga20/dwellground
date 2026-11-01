import { AuthFrame } from "@/features/auth/auth-frame";
import { RecoveryForm } from "@/features/auth/recovery-form";

export const dynamic = "force-dynamic";

export default function ForgotPassword() {
  return <AuthFrame><RecoveryForm mode="forgot" /></AuthFrame>;
}
