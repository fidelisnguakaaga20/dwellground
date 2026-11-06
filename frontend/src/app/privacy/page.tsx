import { AuthFrame } from "@/features/auth/auth-frame";
import { RetentionPage } from "@/features/privacy/privacy-views";

export const dynamic = "force-dynamic";

export default function PrivacyRetentionPage() {
  return <AuthFrame><RetentionPage /></AuthFrame>;
}
