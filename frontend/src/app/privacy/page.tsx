import { AuthFrame } from "@/features/auth/auth-frame";
import { PrivacyNoticeIntro, PrivacyNoticeRest } from "@/features/privacy/privacy-notice";
import { RetentionSchedule } from "@/features/privacy/privacy-views";

export const dynamic = "force-dynamic";

export default function PrivacyPage() {
  return <AuthFrame><PrivacyNoticeIntro /><RetentionSchedule /><PrivacyNoticeRest /></AuthFrame>;
}
