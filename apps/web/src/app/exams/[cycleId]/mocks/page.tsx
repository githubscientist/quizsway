import { MockCatalogue } from "./mock-catalogue";

export const instant = false;

export default async function MockPage({ params }: { params: Promise<{ cycleId: string }> }) {
  const { cycleId } = await params;
  return <MockCatalogue key={cycleId} cycleId={cycleId} />;
}
