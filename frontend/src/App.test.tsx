import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, expect, test, vi } from "vitest";

import type { Schemas } from "@/api/client";

// 假的後端：只在「網路」這一層放假回應，App、useAuth、api/client 都用真的程式。
// api/client.ts 在載入時就記住當時的 fetch 與 Request，所以一定要先換掉、再載入 App（見 openApp）。
function fakeBackend(routes: Record<string, unknown>) {
  // Node 的 Request 不接受 "/api/..." 這種相對網址（瀏覽器可以），這裡補上網域
  class BrowserLikeRequest extends Request {
    constructor(input: RequestInfo | URL, init?: RequestInit) {
      super(typeof input === "string" ? new URL(input, "http://localhost").href : input, init);
    }
  }
  vi.stubGlobal("Request", BrowserLikeRequest);
  vi.stubGlobal("fetch", async (request: Request) => {
    const body = routes[new URL(request.url).pathname];
    // 測試沒準備的 API 一律回 404，不會連到真的後端
    return new Response(JSON.stringify(body ?? { detail: "測試沒有準備這支 API" }), {
      status: body === undefined ? 404 : 200,
      headers: { "Content-Type": "application/json" },
    });
  });
}

async function openApp(path: string) {
  vi.resetModules(); // 讓 api/client.ts 重新載入，記住上面換過的 fetch
  const { default: App } = await import("@/App");
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[path]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const eiffel: Schemas["ScholarshipRow"] = {
  id: 7,
  name: "Eiffel Excellence Scholarship",
  name_zh: "Eiffel 卓越獎學金",
  provider: "Campus France",
  countries: [{ code: "FR", name: "法國" }],
  degrees: ["master"],
  status: "active",
  stale: false,
  next_deadline: "2027-01-08",
  deadline_line: "2026-10-01 → 2027-01-08",
  no_date_text: null,
  score: 86,
  category: null,
  group: "pass",
  time_reason: null,
  unclear: [],
  failed: [],
  amount_headline: "每月 €1,200 起",
  official_url: null,
  has_unseen_changes: false,
};
const list: Schemas["ScholarshipList"] = { rows: [eiffel], scores_outdated: false, semantic: false };

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

test("訪客開首頁看得到獎學金，但看不到分數與問答連結", async () => {
  const visitor: Schemas["AuthMeOut"] = { authenticated: false, user: null, auth_mode: "google" };
  fakeBackend({ "/api/auth/me": visitor, "/api/scholarships": list });

  await openApp("/");

  expect(await screen.findByRole("link", { name: "Eiffel Excellence Scholarship" })).toBeTruthy();
  expect(screen.queryByText("86 分")).toBeNull();
  expect(screen.queryByRole("link", { name: "問答" })).toBeNull();
});

test("管理員開首頁看得到分數與問答連結", async () => {
  const admin: Schemas["AuthMeOut"] = {
    authenticated: true,
    user: { id: 1, email: "owner@example.com", role: "admin" },
    auth_mode: "google",
  };
  fakeBackend({ "/api/auth/me": admin, "/api/scholarships": list });

  await openApp("/");

  expect(await screen.findByText("86 分")).toBeTruthy();
  expect(screen.getByRole("link", { name: "問答" })).toBeTruthy();
});
