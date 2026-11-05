import { AuthFrame } from "@/features/auth/auth-frame";
import { MyReports } from "@/features/moderation/reports";

export const dynamic = "force-dynamic";

export default function ReportsPage() {
  return <AuthFrame><MyReports /></AuthFrame>;
}
