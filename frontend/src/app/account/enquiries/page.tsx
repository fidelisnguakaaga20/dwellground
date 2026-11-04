import { AuthFrame } from "@/features/auth/auth-frame";
import { EnquiryList } from "@/features/listing/enquiries";

export const dynamic = "force-dynamic";

export default function EnquiriesPage() {
  return <AuthFrame><EnquiryList /></AuthFrame>;
}
