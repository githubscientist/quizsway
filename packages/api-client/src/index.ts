import type { paths } from "./schema";

export type ApiPaths = paths;
export type LivenessResponse =
  paths["/v1/health/live"]["get"]["responses"][200]["content"]["application/json"];
export type ReadinessResponse =
  paths["/v1/health/ready"]["get"]["responses"][200]["content"]["application/json"];

