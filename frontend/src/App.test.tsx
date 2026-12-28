import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, expect, test, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { SITE_NAME } from "@/lib/site";

// 假的後端：只在「網路」這一層放假回應，App、useAuth、api/client 都用真的程式。
// api/client.ts 在載入時就記住當時的 fetch 與 Request，所以一定要先換掉、再載入 App（見 openApp）。
// PENDING：這支 API 永遠不回應（用來測載入中的畫面）
const PENDING = Symbol("pending");
function fakeBackend(routes: Record<string, unknown>) {
  const calls: string[] = []; // 記下網頁呼叫過哪些 API
  // Node 的 Request 不接受 "/api/..." 這種相對網址（瀏覽器可以），這裡補上網域
  class BrowserLikeRequest extends Request {
    constructor(input: RequestInfo | URL, init?: RequestInit) {
      super(typeof input === "string" ? new URL(input, "http://localhost").href : input, init);
    }
  }
  vi.stubGlobal("Request", BrowserLikeRequest);
  vi.stubGlobal("fetch", async (request: Request) => {
    const pathname = new URL(request.url).pathname;
    calls.push(pathname);
    const body = routes[pathname];
    if (body === PENDING) return new Promise<Response>(() => {});
    // 測試沒準備的 API 一律回 404，不會連到真的後端
    return new Response(JSON.stringify(body ?? { detail: "測試沒有準備這支 API" }), {
      status: body === undefined ? 404 : 200,
      headers: { "Content-Type": "application/json" },
    });
  });
  return calls;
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
  funding_level: "living",
};
const list: Schemas["ScholarshipList"] = { rows: [eiffel], scores_outdated: false, semantic: false, understood: null, alternatives: [] };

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

const visitor: Schemas["AuthMeOut"] = { authenticated: false, user: null, auth_mode: "google" };

test("訪客的畫面上沒有任何登入連結或「登入」字樣", async () => {
  fakeBackend({ "/api/auth/me": visitor, "/api/scholarships": list });

  await openApp("/");

  await screen.findByRole("link", { name: "Eiffel Excellence Scholarship" });
  expect(document.body.textContent).not.toContain("登入");
  expect(document.querySelector('a[href*="/api/auth/login"]')).toBeNull();
});

test("沒登入的人開工作台網址，看到的是找不到頁面，也不會呼叫受保護的 API", async () => {
  const calls = fakeBackend({ "/api/auth/me": visitor });

  await openApp("/notifications");

  expect(await screen.findByRole("heading", { name: "找不到這個頁面" })).toBeTruthy();
  expect(document.body.textContent).not.toContain("登入");
  expect(calls).toEqual(["/api/auth/me"]);
});

test("打錯的網址也顯示找不到頁面", async () => {
  fakeBackend({ "/api/auth/me": visitor });

  await openApp("/no-such-page");

  expect(await screen.findByRole("heading", { name: "找不到這個頁面" })).toBeTruthy();
  expect(screen.getByRole("link", { name: "回獎學金列表" })).toBeTruthy();
});

test("登入狀態還在載入時顯示載入畫面，不先顯示訪客的導覽", async () => {
  fakeBackend({ "/api/auth/me": PENDING });

  await openApp("/");

  expect(await screen.findByLabelText("載入中")).toBeTruthy();
  expect(screen.queryByRole("navigation")).toBeNull();
});

const owner: Schemas["AuthMeOut"] = {
  authenticated: true,
  user: { id: 1, email: "owner@example.com", role: "admin" },
  auth_mode: "google",
};

test("管理員的導覽有獎學金、問答、通知，並標出目前在哪一頁", async () => {
  fakeBackend({ "/api/auth/me": owner });

  await openApp("/ask");

  const nav = within(await screen.findByRole("navigation", { name: "主要導覽" }));
  expect(nav.getByRole("link", { name: "獎學金" }).getAttribute("aria-current")).toBeNull();
  expect(nav.getByRole("link", { name: "問答" }).getAttribute("aria-current")).toBe("page");
  expect(nav.getByRole("link", { name: "通知" })).toBeTruthy();
});

test("管理員的帳號選單有個人資料、設定、紀錄與登出", async () => {
  fakeBackend({ "/api/auth/me": owner, "/api/scholarships": list });

  await openApp("/");
  await userEvent.click(await screen.findByRole("button", { name: "帳號選單" }));

  for (const name of ["個人資料", "設定", "紀錄", "登出"]) {
    expect(await screen.findByRole("menuitem", { name })).toBeTruthy();
  }
});

test("訪客搜尋時，畫面上也不會提到登入或管理員", async () => {
  fakeBackend({ "/api/auth/me": visitor, "/api/scholarships": list });

  await openApp("/?q=eiffel");

  await screen.findByRole("link", { name: "Eiffel Excellence Scholarship" });
  expect(document.body.textContent).not.toContain("登入");
  expect(document.body.textContent).not.toContain("管理員");
});

test("頁尾顯示品牌名，並保留台灣時間的說明", async () => {
  fakeBackend({ "/api/auth/me": visitor, "/api/scholarships": list });

  await openApp("/");

  const footer = await screen.findByRole("contentinfo");
  expect(footer.textContent).toContain(SITE_NAME);
  expect(footer.textContent).toContain("頁面上的時間都是台灣時間。");
});
