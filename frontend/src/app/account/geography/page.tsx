import { AuthFrame } from "@/features/auth/auth-frame";
import { LocationView } from "@/features/property/location-view";

export const dynamic = "force-dynamic";

export default function GeographyPage() {
  return <AuthFrame><LocationView /></AuthFrame>;
}
