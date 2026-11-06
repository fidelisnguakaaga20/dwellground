import { AuthFrame } from "@/features/auth/auth-frame";
import { ReopenPage } from "@/features/privacy/privacy-views";

export const dynamic = "force-dynamic";

export default function ReopenAccountPage() {
  return <AuthFrame><ReopenPage /></AuthFrame>;
}
