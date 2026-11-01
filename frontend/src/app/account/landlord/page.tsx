import { AuthFrame } from "@/features/auth/auth-frame";
import { LandlordEnrollmentView } from "@/features/property/landlord-enrollment-view";

export const dynamic = "force-dynamic";

export default function LandlordEnrollment() { return <AuthFrame><LandlordEnrollmentView /></AuthFrame>; }
