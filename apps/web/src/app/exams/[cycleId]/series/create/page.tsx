import { SeriesEditor } from "./series-editor";

export const instant = false;

export default async function SeriesCreatePage({
  params,
}: {
  params: Promise<{ cycleId: string }>;
}) {
  const { cycleId } = await params;
  return <SeriesEditor key={cycleId} cycleId={cycleId} />;
}
