import { AuthFrame } from "@/features/auth/auth-frame";
import { StaffPage } from "@/features/staff/staff-admin";

export const dynamic = "force-dynamic";

export default function StaffAdministrationPage() {
  return <AuthFrame><StaffPage /></AuthFrame>;
}
