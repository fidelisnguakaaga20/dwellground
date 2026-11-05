import { AuthFrame } from "@/features/auth/auth-frame";
import { ViewingList } from "@/features/listing/viewings";

export const dynamic = "force-dynamic";

export default function ViewingsPage() {
  return <AuthFrame><ViewingList /></AuthFrame>;
}
