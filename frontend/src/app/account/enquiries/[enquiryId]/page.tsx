import { AuthFrame } from "@/features/auth/auth-frame";
import { EnquiryThread } from "@/features/listing/enquiries";

export const dynamic = "force-dynamic";

export default async function EnquiryPage({ params }: { params: Promise<{ enquiryId: string }> }) {
  const { enquiryId } = await params;
  return <AuthFrame><EnquiryThread enquiryId={enquiryId} /></AuthFrame>;
}
