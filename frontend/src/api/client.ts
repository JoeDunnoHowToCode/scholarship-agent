import createClient from "openapi-fetch";

import type { components, paths } from "./schema";

// 同一個網址呼叫 API，並明確帶上同源 Cookie（ADR-072、ADR-154）
export const api = createClient<paths>({ baseUrl: "", credentials: "same-origin" });

// 後端的 Pydantic 模型產生的型別（ADR-067），例如 Schemas["ScholarshipRow"]
export type Schemas = components["schemas"];

export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

// openapi-fetch 不會丟出錯誤，而是回傳 { data, error }；TanStack Query 要靠丟出錯誤才知道失敗
export function unwrap<T>(result: { data?: T; error?: unknown; response: Response }): T {
  if (result.data !== undefined) return result.data;
  throw new ApiError(errorMessage(result.error, result.response.status), result.response.status);
}

function errorMessage(error: unknown, status: number): string {
  const detail = (error as { detail?: unknown } | undefined)?.detail;
  if (typeof detail === "string") return detail;
  // FastAPI 的格式錯誤（422）：detail 是一串錯誤，每一個都有 msg
  if (Array.isArray(detail)) return detail.map((item: { msg?: string }) => item.msg ?? "").join("；");
  return `API 錯誤（${status}）`;
}
