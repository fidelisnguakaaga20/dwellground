import { AuthForm } from "@/features/auth/auth-form";
import { AuthFrame } from "@/features/auth/auth-frame";

export default function LoginPage() {
  return <AuthFrame><AuthForm mode="login" /></AuthFrame>;
}
