import { cleanup, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { currentUrl, fakeBackend, openApp, owner } from "@/test/app";

// 台灣時間 2026-12-16 中午
beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-12-16T04:00:00Z") });
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const event = (id: number, created_at: string, change: Partial<Schemas["EventOut"]> = {}): Schemas["EventOut"] => ({
  id,
  kind: "change",
  title: `範例獎學金 ${id}`,
  scholarship_id: id,
  lines: ["截止日 2027-01-10 → 2027-01-15"],
  url: null,
  status: "sent",
  created_at,
  sent_at: created_at,
  ...change,
});
const system = event(9, "2026-12-16T00:30:00Z", { kind: "system", title: "每日檢查報告", scholarship_id: null, lines: ["檢查了 12 個網站"] });

test("依台灣日期分組，每則有變更內容與時間，點標題到詳細頁", async () => {
  // 2026-12-15T17:00Z 是台灣 16 日凌晨 1 點，要算在今天
  fakeBackend({
    "/api/auth/me": owner,
    "/api/events": [event(1, "2026-12-16T00:12:00Z"), event(2, "2026-12-15T17:00:00Z"), event(3, "2026-12-15T00:10:00Z"), event(4, "2026-12-01T00:10:00Z")],
  });
  await openApp("/notifications");
  const today = within(await screen.findByRole("region", { name: "今天" }));
  expect(today.getAllByRole("link").map((link) => link.getAttribute("href"))).toEqual(["/scholarships/1", "/scholarships/2"]);
  expect(today.getAllByText("截止日 2027-01-10 → 2027-01-15")).toHaveLength(2);
  expect(today.getByText("08:12")).toBeTruthy();
  expect(today.getByText("01:00")).toBeTruthy();
  expect(within(screen.getByRole("region", { name: "昨天" })).getByRole("link", { name: "範例獎學金 3" })).toBeTruthy();
  expect(within(screen.getByRole("region", { name: "2026/12/01" })).getByRole("link", { name: "範例獎學金 4" })).toBeTruthy();
});

test("點通知的內容也會到詳細頁，不用對準標題", async () => {
  fakeBackend({ "/api/auth/me": owner, "/api/events": [event(1, "2026-12-16T00:12:00Z")] });
  await openApp("/notifications");
  await userEvent.click(await screen.findByText("截止日 2027-01-10 → 2027-01-15"));
  expect(currentUrl()).toBe("/scholarships/1");
});

test("可以只看系統通知，選到的記在網址", async () => {
  fakeBackend({ "/api/auth/me": owner, "/api/events": [event(1, "2026-12-16T00:12:00Z"), system] });
  await openApp("/notifications");
  await userEvent.click(await screen.findByRole("button", { name: "系統", pressed: false }));
  expect(screen.getByRole("button", { name: "系統", pressed: true })).toBeTruthy();
  expect(screen.getByText("每日檢查報告")).toBeTruthy();
  expect(screen.queryByText("範例獎學金 1")).toBeNull();
  expect(currentUrl()).toBe("/notifications?kind=system");
});

test("沒有通知時說明什麼時候會有", async () => {
  fakeBackend({ "/api/auth/me": owner, "/api/events": [] });
  await openApp("/notifications");
  expect(await screen.findByText("還沒有通知。找到新的獎學金、日期有變或快截止時，會列在這裡。")).toBeTruthy();
});
