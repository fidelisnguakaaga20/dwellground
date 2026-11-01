import { AuthFrame } from "@/features/auth/auth-frame";
import { ObservationView } from "@/features/area/observation-view";

export const dynamic = "force-dynamic";

export default function AreaObservationsPage() { return <AuthFrame><ObservationView /></AuthFrame>; }
