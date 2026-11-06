import { AuthFrame } from "@/features/auth/auth-frame";
import { MyDataPage } from "@/features/privacy/privacy-views";

export const dynamic = "force-dynamic";

export default function AccountPrivacyPage() {
  return <AuthFrame><MyDataPage /></AuthFrame>;
}
