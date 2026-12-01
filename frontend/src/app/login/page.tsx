import { AuthForm } from "@/features/auth/auth-form";
import { AuthFrame } from "@/features/auth/auth-frame";

export default async function LoginPage({ searchParams }: { searchParams: Promise<{ for?: string | string[]; staff?: string | string[] }> }) {
  const { for: goal, staff } = await searchParams;
  return <AuthFrame><AuthForm mode="login" landlord={goal === "landlord"} staff={staff === "1"} /></AuthFrame>;
}
