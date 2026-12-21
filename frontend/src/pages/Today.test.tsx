import { cleanup, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { currentUrl, fakeBackend, listOf, openApp, owner, sampleRow, visitor } from "@/test/app";

// 台灣時間 2026-12-17 凌晨 1 點（UTC 還是 16 日）：確認日期照台灣時間算
beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-12-16T17:00:00Z") });
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const open = (id: number, name: string, closes: string, change = {}) =>
  sampleRow({ id, name, group: "pass", score: 50, next_deadline: `${closes}T09:59:00Z`, deadline_line: `2026-10-01 → ${closes}（開放中）`, ...change });
const event = (id: number, change: Partial<Schemas["EventOut"]> = {}): Schemas["EventOut"] => ({
  id,
  kind: "change",
  title: `範例通知 ${id}`,
  scholarship_id: id,
  lines: ["截止日 2027-01-10 → 2027-01-15"],
  url: null,
  status: "sent",
  created_at: "2026-12-16T00:12:00Z",
  sent_at: "2026-12-16T00:12:00Z",
  ...change,
});
const block = async (name: string) => within(await screen.findByRole("region", { name }));
const linksOf = (region: Awaited<ReturnType<typeof block>>) =>
  region.getAllByRole("listitem").map((item) => within(item).getByRole("link").getAttribute("href"));

test("管理員開首頁會到「今天」，標題上面是台灣時間的日期與星期", async () => {
  fakeBackend({ "/api/auth/me": owner, "/api/scholarships": listOf(), "/api/events": [] });
  await openApp("/");
  expect(await screen.findByRole("heading", { level: 1, name: "今天要處理的事" })).toBeTruthy();
  expect(screen.getByText("2026-12-17 · 星期四")).toBeTruthy();
  expect(currentUrl()).toBe("/today");
  const nav = within(screen.getByRole("navigation", { name: "主要導覽" }));
  expect(nav.getAllByRole("link").map((link) => link.textContent)).toEqual(["今天", "獎學金", "問答", "通知"]);
  expect(nav.getByRole("link", { name: "今天" }).getAttribute("aria-current")).toBe("page");
});

test("「快截止」列截止日最近的 3 筆；還沒開放的、有條件不符合的不列", async () => {
  fakeBackend({
    "/api/auth/me": owner,
    "/api/events": [],
    "/api/scholarships": listOf(
      open(1, "第四近", "2027-03-01"),
      open(2, "第二近", "2027-01-15"),
      open(3, "最近", "2027-01-08"),
      open(4, "第三近", "2027-02-01"),
      open(5, "不符合國籍", "2026-12-20", { failed: ["nationality"] }),
      open(6, "還沒開放", "2026-12-30", { deadline_line: "2026-12-25 → 2026-12-30（即將開放）" }),
    ),
  });
  await openApp("/today");
  const due = await block("快截止");
  await due.findByText("最近");
  expect(linksOf(due)).toEqual(["/scholarships/3", "/scholarships/2", "/scholarships/4"]);
  expect(due.getByText("2027-01-08")).toBeTruthy();
  expect(due.getByText("剩 22 天")).toBeTruthy();
});

test("「最適合你」列還能申請的裡面適合度最高的 3 筆，各有一句理由", async () => {
  fakeBackend({
    "/api/auth/me": owner,
    "/api/events": [],
    "/api/scholarships": listOf(
      open(1, "甲", "2027-03-01", { score: 74 }),
      open(2, "乙", "2027-03-01", { score: 86.4 }),
      open(3, "丙", "2027-03-01", { score: 81, unclear: ["nationality"] }),
      open(4, "丁", "2027-03-01", { score: 60 }),
      open(5, "已截止", "2026-03-01", { score: 99, group: "fail", deadline_line: "2025-10-01 → 2026-03-01（已截止）" }),
    ),
  });
  await openApp("/today");
  const best = await block("最適合你");
  await best.findByText("乙");
  expect(linksOf(best)).toEqual(["/scholarships/2", "/scholarships/3", "/scholarships/1"]);
  expect(best.getByText("86 分")).toBeTruthy();
  expect(best.getByText("國籍待確認")).toBeTruthy();
  expect(best.getAllByText("國籍與學位都符合，現在還能申請")).toHaveLength(2);
});

test("「最適合你」不列剛截止的；還沒開放的寫哪一天開放，不說現在能申請", async () => {
  fakeBackend({
    "/api/auth/me": owner,
    "/api/events": [],
    "/api/scholarships": listOf(
      // group 是每天評分時算的，申請日期那一行是當下算的：剛截止時 group 可能還是 pass
      open(1, "剛截止", "2026-12-16", { score: 99, deadline_line: "2026-10-01 → 2026-12-16（已截止）" }),
      open(2, "還沒開放", "2027-03-01", { score: 80, deadline_line: "2027-01-05 → 2027-03-01（即將開放）" }),
    ),
  });
  await openApp("/today");
  const best = await block("最適合你");
  await best.findByText("國籍與學位都符合，2027-01-05 開放申請");
  expect(linksOf(best)).toEqual(["/scholarships/2"]);
});

test("「有變更」列最近 5 則和獎學金有關的通知，不列系統通知", async () => {
  fakeBackend({
    "/api/auth/me": owner,
    "/api/scholarships": listOf(),
    "/api/events": [event(90, { kind: "system", scholarship_id: null }), ...[1, 2, 3, 4, 5, 6].map((id) => event(id))],
  });
  await openApp("/today");
  const changed = await block("有變更");
  await changed.findByText("範例通知 1");
  expect(linksOf(changed)).toEqual([1, 2, 3, 4, 5].map((id) => `/scholarships/${id}`));
});

test("沒有資料時每一塊都有說明", async () => {
  fakeBackend({ "/api/auth/me": owner, "/api/scholarships": listOf(), "/api/events": [] });
  await openApp("/today");
  expect(await screen.findByText("目前沒有開放申請中的獎學金。")).toBeTruthy();
  expect(screen.getByText("目前沒有還能申請又評過分的獎學金。")).toBeTruthy();
  expect(await screen.findByText("最近沒有變更。")).toBeTruthy();
});

test("通知讀不到時，其他兩塊照常顯示", async () => {
  fakeBackend({ "/api/auth/me": owner, "/api/scholarships": listOf(open(1, "甲", "2027-01-08")) });
  await openApp("/today");
  expect(await (await block("有變更")).findByText("讀不到通知，請重新整理頁面再試一次。")).toBeTruthy();
  expect((await block("快截止")).getByText("甲")).toBeTruthy();
});

test("訪客開 /today 是找不到頁面", async () => {
  fakeBackend({ "/api/auth/me": visitor });
  await openApp("/today");
  expect(await screen.findByRole("heading", { name: "找不到這個頁面" })).toBeTruthy();
});

test("「看全部獎學金」連到關掉「只看開放中」的列表（列表預設只看開放中，issue #113）", async () => {
  fakeBackend({ "/api/auth/me": owner, "/api/scholarships": listOf(open(1, "Alpha Grant", "2027-01-08")), "/api/events": [] });
  await openApp("/today");
  const link = await screen.findByRole("link", { name: /看全部獎學金/ });
  expect(link.getAttribute("href")).toBe("/scholarships?open=0");
});
