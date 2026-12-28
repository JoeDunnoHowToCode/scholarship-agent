// 給頁面測試共用：假的後端（只在「網路」這一層）與打開整個 App 的函式。
// App、useAuth、api/client 都用真的程式；api/client.ts 載入時就記住當時的 fetch 與 Request，
// 所以一定要先換掉、再載入 App（openApp 會做）。
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router";
import { vi } from "vitest";

import type { Schemas } from "@/api/client";

export type Row = Schemas["ScholarshipRow"];

export const visitor: Schemas["AuthMeOut"] = { authenticated: false, user: null, auth_mode: "google" };
export const owner: Schemas["AuthMeOut"] = {
  authenticated: true,
  user: { id: 1, email: "owner@example.com", role: "admin" },
  auth_mode: "google",
};

// 一筆範例獎學金；change 蓋掉想改的欄位
export function sampleRow(change: Partial<Row>): Row {
  return {
    id: 1,
    name: "Sample Scholarship",
    provider: "範例機構",
    countries: [{ code: "FR", name: "法國" }],
    degrees: ["master"],
    status: "active",
    stale: false,
    next_deadline: "2027-01-08T09:59:00Z",
    deadline_line: "2026-10-01 → 2027-01-08（開放中）",
    no_date_text: null,
    score: null,
    category: null,
    group: null,
    time_reason: null,
    unclear: [],
    failed: [],
    amount_headline: "每月 €1,000",
    official_url: null,
    has_unseen_changes: false,
    funding_level: "living",
    ...change,
  };
}
// 一筆詳細頁的範例資料（內容最少：清單都是空的）
export const sampleDetail: Schemas["ScholarshipDetail"] = {
  id: 7,
  has_unseen_changes: false,
  name: "Sample Scholarship",
  provider: "範例機構",
  countries: [{ code: "FR", name: "法國" }],
  degrees: ["master"],
  fields: [],
  coverage: null,
  amount: null,
  amounts: [],
  deadline_line: null,
  amount_headline: null,
  language_requirements: null,
  other_eligibility: null,
  how_to_apply: "unclear",
  how_to_apply_evidence: null,
  how_to_apply_check: null,
  no_date_text: null,
  nationality_groups: [],
  nationality_scope: "unclear",
  nationalities: [],
  nationality_conditions: null,
  nationality_evidence: null,
  nationality_check: null,
  degrees_evidence: null,
  degrees_check: null,
  official_url: null,
  status: "active",
  stale: false,
  last_verified_at: null,
  categories: [],
  cycles: [],
  summary: [],
  offered: "unclear",
  offered_evidence: null,
  next_cycle_note: null,
  next_cycle_evidence: null,
  other_dates: [],
  requirements: [],
  scores: [],
  changes: [],
  tie: null,
  tie_owner: null,
  funding_level: "unknown",
  siblings: [],
};
export const listOf = (...rows: Row[]): Schemas["ScholarshipList"] => ({ rows, scores_outdated: false, semantic: false, understood: null, alternatives: [] });

// routes：路徑 → 回應內容；沒準備的 API 一律回 404，不會連到真的後端。
// 同一個網址的讀取與存檔要不同回應時，存檔寫成 "PUT /api/profile"；值是 undefined 代表這次失敗（404）。
// 回傳 calls：網頁呼叫過的網址（含 ? 後面的查詢參數）
export function fakeBackend(routes: Record<string, unknown>) {
  const calls: string[] = [];
  // Node 的 Request 不接受 "/api/..." 這種相對網址（瀏覽器可以），這裡補上網域
  class BrowserLikeRequest extends Request {
    constructor(input: RequestInfo | URL, init?: RequestInit) {
      super(typeof input === "string" ? new URL(input, "http://localhost").href : input, init);
    }
  }
  vi.stubGlobal("Request", BrowserLikeRequest);
  vi.stubGlobal("fetch", async (request: Request) => {
    const url = new URL(request.url);
    calls.push(url.pathname + url.search);
    const withMethod = `${request.method} ${url.pathname}`;
    const body = withMethod in routes ? routes[withMethod] : routes[url.pathname];
    return new Response(JSON.stringify(body ?? { detail: "測試沒有準備這支 API" }), {
      status: body === undefined ? 404 : 200,
      headers: { "Content-Type": "application/json" },
    });
  });
  return calls;
}

// 把目前的網址寫在畫面外的一個元素上，測試用 currentUrl() 讀
function ShowUrl() {
  const location = useLocation();
  return <output data-testid="url" hidden>{location.pathname + location.search}</output>;
}
export const currentUrl = () => document.querySelector('[data-testid="url"]')?.textContent;

export async function openApp(path: string) {
  vi.resetModules(); // 讓 api/client.ts 重新載入，記住上面換過的 fetch
  const { default: App } = await import("@/App");
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[path]}>
        <App />
        <ShowUrl />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}
