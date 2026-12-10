export type MockSummary = {
  id: string;
  cycleId: string;
  title: string;
  durationSeconds: number;
  correctPoints: number;
  incorrectPenalty: number;
  questionCount: number;
};

export type MockAttempt = {
  mock: MockSummary;
  status: "IN_PROGRESS" | "SUBMITTED";
  startedAt: string;
  deadlineAt: string;
  serverTime: string;
  submittedAt?: string;
  revision: number;
  score?: number;
  maximumScore?: number;
  questions: Array<{
    index: number;
    stem: string;
    options: Array<{ id: string; text: string }>;
    selectedOptionId?: string;
    flagged: boolean;
    correctOptionId?: string;
    explanation?: string;
    correct?: boolean;
  }>;
};

export function points(value: number): string {
  return (value / 100).toFixed(2);
}

export function durationText(seconds: number): string {
  const minutes = Math.floor(seconds / 60);
  const remainder = seconds % 60;
  return remainder ? `${minutes} min ${remainder} sec` : `${minutes} min`;
}
