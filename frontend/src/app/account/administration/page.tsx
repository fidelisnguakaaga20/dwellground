import { AuthFrame } from "@/features/auth/auth-frame";
import { ManagedAccountsView } from "@/features/auth/managed-accounts-view";

export const dynamic = "force-dynamic";

export default function AccountAdministration() { return <AuthFrame><ManagedAccountsView /></AuthFrame>; }
