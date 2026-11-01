import { AuthFrame } from "@/features/auth/auth-frame";
import { StaffSetupView } from "@/features/auth/staff-setup-view";

export const dynamic = "force-dynamic";

export default function StaffSetup() { return <AuthFrame><StaffSetupView /></AuthFrame>; }
