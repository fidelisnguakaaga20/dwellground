import { AreaGuide } from "@/features/area/public-areas";

export const dynamic = "force-dynamic";

export default async function AreaGuidePage({ params }: { params: Promise<{ areaId: string }> }) {
  const { areaId } = await params;
  return <AreaGuide areaId={areaId} />;
}
