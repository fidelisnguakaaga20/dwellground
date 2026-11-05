import { AuthFrame } from "@/features/auth/auth-frame";
import { ModerationView } from "@/features/moderation/reports";

export const dynamic = "force-dynamic";

export default function ModerationPage() {
  return <AuthFrame><ModerationView /></AuthFrame>;
}
