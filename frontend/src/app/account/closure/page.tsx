import { AuthFrame } from "@/features/auth/auth-frame";
import { ClosureView } from "@/features/auth/closure-view";

export const dynamic = "force-dynamic";

export default function AccountClosure() { return <AuthFrame><ClosureView /></AuthFrame>; }
