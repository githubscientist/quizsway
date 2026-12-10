import { MockEditor } from "./mock-editor";

export const instant = false;

export default async function MockCreatePage({
  params,
}: {
  params: Promise<{ cycleId: string }>;
}) {
  const { cycleId } = await params;
  return <MockEditor key={cycleId} cycleId={cycleId} />;
}
