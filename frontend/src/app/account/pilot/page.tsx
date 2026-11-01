import { AuthFrame } from "@/features/auth/auth-frame";
import { PilotView } from "@/features/property/pilot-view";

export const dynamic = "force-dynamic";

export default function PilotPage() { return <AuthFrame><PilotView /></AuthFrame>; }
