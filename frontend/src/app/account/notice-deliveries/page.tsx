import { AuthFrame } from "@/features/auth/auth-frame";
import { DeliveriesPage } from "@/features/notice/notices";

export const dynamic = "force-dynamic";

export default function NoticeDeliveriesPage() {
  return <AuthFrame><DeliveriesPage /></AuthFrame>;
}
