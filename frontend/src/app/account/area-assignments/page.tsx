import { AuthFrame } from "@/features/auth/auth-frame";
import { AssignmentsView } from "@/features/area/assignments-view";

export const dynamic = "force-dynamic";

export default function Page() { return <AuthFrame><AssignmentsView /></AuthFrame>; }
