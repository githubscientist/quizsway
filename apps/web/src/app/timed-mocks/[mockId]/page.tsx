import { MockPractice } from "./mock-practice";

export const instant = false;

export default async function MockPage({ params }: { params: Promise<{ mockId: string }> }) {
  const { mockId } = await params;
  return <MockPractice key={mockId} mockId={mockId} />;
}
