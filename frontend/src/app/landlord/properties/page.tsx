import { AuthFrame } from "@/features/auth/auth-frame";
import { PropertyDraftsView } from "@/features/property/property-drafts-view";

export const dynamic = "force-dynamic";

export default function PropertyDrafts() { return <AuthFrame><PropertyDraftsView /></AuthFrame>; }
