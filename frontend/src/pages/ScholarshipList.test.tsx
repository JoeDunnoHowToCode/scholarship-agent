import { cleanup, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";

import { currentUrl, fakeBackend, listOf, openApp, owner, sampleRow, visitor } from "@/test/app";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const cardNames = () => screen.getAllByRole("heading", { level: 3 }).map((heading) => heading.textContent);

test("按篩選鈕會帶著條件重新查詢，選中的鈕標成已按下", async () => {
  const calls = fakeBackend({ "/api/auth/me": visitor, "/api/scholarships": listOf(sampleRow({ name: "Alpha Grant" })) });
  await openApp("/scholarships");

  // issue #113：沒有參數時「只看開放中」預設是開的，按一下變成關
  const openOnly = await screen.findByRole("button", { name: "只看開放中" });
  expect(openOnly.getAttribute("aria-pressed")).toBe("true");
  await userEvent.click(openOnly);
  await userEvent.click(screen.getByRole("button", { name: "碩士" }));

  expect(openOnly.getAttribute("aria-pressed")).toBe("false");
  expect(screen.getByRole("button", { name: "碩士" }).getAttribute("aria-pressed")).toBe("true");
  await waitFor(() => expect(calls).toContain("/api/scholarships?degree=master"));
});

test("管理員可以改成依截止日排序", async () => {
  const far = sampleRow({ id: 1, name: "Far But Fits", score: 90, group: "pass", next_deadline: "2027-03-31T09:59:00Z" });
  const soon = sampleRow({ id: 2, name: "Soon But Weak", score: 60, group: "pass", next_deadline: "2027-01-08T09:59:00Z" });
  fakeBackend({ "/api/auth/me": owner, "/api/scholarships": listOf(far, soon) });
  await openApp("/scholarships");

  await screen.findByRole("link", { name: "Far But Fits" });
  expect(cardNames()).toEqual(["Far But Fits", "Soon But Weak"]);
  await userEvent.click(screen.getByRole("button", { name: "依截止日" }));

  expect(cardNames()).toEqual(["Soon But Weak", "Far But Fits"]);
});

test("訪客沒有排序的選項", async () => {
  fakeBackend({ "/api/auth/me": visitor, "/api/scholarships": listOf(sampleRow({ name: "Alpha Grant" })) });
  await openApp("/scholarships");

  await screen.findByRole("link", { name: "Alpha Grant" });
  expect(screen.queryByRole("button", { name: "依截止日" })).toBeNull();
});

test("沒有符合的獎學金時有說明", async () => {
  fakeBackend({ "/api/auth/me": visitor, "/api/scholarships": listOf() });
  await openApp("/scholarships?degree=phd");

  expect(await screen.findByRole("heading", { name: "沒有符合條件的獎學金" })).toBeTruthy();
  expect(screen.getByRole("button", { name: "清除所有篩選" })).toBeTruthy();
});

test("讀不到資料時有說明", async () => {
  fakeBackend({ "/api/auth/me": visitor }); // 沒有準備 /api/scholarships，會回 404

  await openApp("/scholarships");

  expect(await screen.findByText("讀不到獎學金")).toBeTruthy();
});

test("管理員開舊的首頁網址（帶篩選條件），轉到列表頁時條件還在", async () => {
  fakeBackend({ "/api/auth/me": owner, "/api/scholarships": listOf(sampleRow({})) });
  await openApp("/?open=1&degree=master");
  await screen.findByRole("heading", { level: 1, name: "獎學金" });
  expect(currentUrl()).toBe("/scholarships?open=1&degree=master");
});

test("搜尋字被認成領域分類時，寫出只列哪個領域，搜尋字留在網址上", async () => {
  // issue #134：搜「AI」由後端換成「人工智慧」分類；沒有分類的篩選按鈕，所以要用文字告訴訪客
  const understood = { country: "DE", degree: null, q: "AI", tags: ["人工智慧"] };
  fakeBackend({ "/api/auth/me": visitor, "/api/scholarships": { ...listOf(sampleRow({ name: "Alpha Grant" })), understood } });
  await openApp(`/scholarships?${new URLSearchParams({ q: "AI 德國" })}`);

  expect(await screen.findByText(/共 1 筆，只列「人工智慧」領域的獎學金/)).toBeTruthy();
  await waitFor(() => expect(currentUrl()).toBe("/scholarships?q=AI&country=DE"));
});
