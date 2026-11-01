import { AuthFrame } from "@/features/auth/auth-frame";
import { EvidencePolicyView } from "@/features/property/evidence-policy-view";

export const dynamic = "force-dynamic";

export default function EvidencePolicyPage() { return <AuthFrame><EvidencePolicyView /></AuthFrame>; }
