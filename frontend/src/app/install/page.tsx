import { AuthFrame } from "@/features/auth/auth-frame";
import { InstallView } from "@/features/pwa/install-view";

export default function InstallPage() {
  return <AuthFrame><InstallView /></AuthFrame>;
}
