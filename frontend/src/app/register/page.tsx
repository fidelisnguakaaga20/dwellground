import { AuthForm } from "@/features/auth/auth-form";
import { AuthFrame } from "@/features/auth/auth-frame";

export default async function RegisterPage({ searchParams }: { searchParams: Promise<{ for?: string | string[] }> }) {
  const { for: goal } = await searchParams;
  return <AuthFrame><AuthForm mode="register" landlord={goal === "landlord"} /></AuthFrame>;
}
