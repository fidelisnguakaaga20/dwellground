import { AuthFrame } from "@/features/auth/auth-frame";
import { SecurityView } from "@/features/auth/security-view";

export const dynamic = "force-dynamic";

export default function AccountSecurity() { return <AuthFrame><SecurityView /></AuthFrame>; }
