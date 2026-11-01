import { AuthForm } from "@/features/auth/auth-form";
import { AuthFrame } from "@/features/auth/auth-frame";

export default function RegisterPage() {
  return <AuthFrame><AuthForm mode="register" /></AuthFrame>;
}
