import { cleanup, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { fakeBackend, openApp, owner } from "@/test/app";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

// 虛構的個人資料；存檔也只打到假的後端
const profile: Schemas["ProfileOut"] = {
  nationality: "FR",
  target_degree: "master",
  current_major: "範例科系",
  target_fields: ["範例領域"],
  target_countries: ["DE"],
  version: 3,
  updated_at: "2026-12-01T00:00:00Z",
};
const base = {
  "/api/auth/me": owner,
  "/api/profile/countries": [
    { code: "FR", name: "法國" },
    { code: "DE", name: "德國" },
  ],
};

test("每個欄位都有看得到的標籤", async () => {
  fakeBackend({ ...base, "/api/profile": profile });
  await openApp("/profile");
  for (const label of ["國籍（必填）", "想讀的學位（必填）", "目前科系（選填）", "想讀的領域（選填，可加多個）", "想去的國家（選填，可選多個）"]) {
    expect(await screen.findByLabelText(label)).toBeTruthy();
  }
});

test("沒選國籍就存檔：錯誤寫在國籍欄位，而且沒有送出", async () => {
  // /api/profile 回 404 代表還沒有個人資料，顯示空白表單
  const calls = fakeBackend(base);
  await openApp("/profile");
  await userEvent.click(await screen.findByRole("button", { name: "存檔" }));
  const field = screen.getByLabelText("國籍（必填）");
  expect(field.getAttribute("aria-invalid")).toBe("true");
  expect(document.getElementById(field.getAttribute("aria-describedby") ?? "")?.textContent).toBe("請選一個國籍，才能判斷你能不能申請。");
  expect(document.activeElement).toBe(field);
  expect(calls.filter((url) => url === "/api/profile")).toHaveLength(1); // 只有打開頁面時讀的那一次
});

test("存檔成功時說已存檔，並提醒評分會重新計算", async () => {
  const routes: Record<string, unknown> = { ...base, "/api/profile": profile };
  fakeBackend(routes);
  await openApp("/profile");
  await userEvent.type(await screen.findByLabelText("目前科系（選填）"), "二");
  expect(screen.getByRole("status").textContent).toBe("有修改還沒存檔");
  // 假的後端換成存檔後的樣子：內容變了，版本號加一
  routes["/api/profile"] = { ...profile, current_major: "範例科系二", version: 4 };
  await userEvent.click(screen.getByRole("button", { name: "存檔" }));
  expect(await screen.findByText("已存檔。適合度會在背景重新計算，大約幾分鐘後更新。")).toBeTruthy();
});

test("存檔失敗時說明原因，填好的內容還在", async () => {
  fakeBackend({ ...base, "/api/profile": profile, "PUT /api/profile": undefined });
  await openApp("/profile");
  const major = (await screen.findByLabelText("目前科系（選填）")) as HTMLInputElement;
  await userEvent.type(major, "二");
  await userEvent.click(screen.getByRole("button", { name: "存檔" }));
  expect((await screen.findByRole("alert")).textContent).toContain("沒有存檔");
  expect(major.value).toBe("範例科系二");
});
