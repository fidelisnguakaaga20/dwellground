import { AuthFrame } from "@/features/auth/auth-frame";
import { NoticesPage } from "@/features/notice/notices";

export const dynamic = "force-dynamic";

export default function NotificationsPage() {
  return <AuthFrame><NoticesPage /></AuthFrame>;
}
