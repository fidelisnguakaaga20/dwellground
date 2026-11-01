import { AccountView } from "@/features/auth/account-view";
import { AuthFrame } from "@/features/auth/auth-frame";

export default function AccountPage() {
  return <AuthFrame><AccountView /></AuthFrame>;
}
