import { cleanup, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";

import { currentUrl, fakeBackend, listOf, openApp, sampleDetail, sampleRow, visitor } from "@/test/app";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

test("首頁的大標題是「夢想，從這裡啟航」，大圖是裝飾（螢幕閱讀器會略過）", async () => {
  fakeBackend({ "/api/auth/me": visitor, "/api/scholarships": listOf() });
  await openApp("/");

  const title = await screen.findByRole("heading", { level: 1, name: "夢想，從這裡啟航" });
  const drawings = [...title.closest("section")!.querySelectorAll("svg")];
  expect(drawings.length).toBeGreaterThan(0);
  expect(drawings.every((svg) => svg.getAttribute("aria-hidden") === "true")).toBe(true);
  expect(screen.getByRole("link", { name: "獎學金" }).getAttribute("href")).toBe("/scholarships");
});

test("在首頁搜尋會帶著搜尋字到列表頁", async () => {
  fakeBackend({ "/api/auth/me": visitor, "/api/scholarships": listOf() });
  await openApp("/");

  await userEvent.type(await screen.findByRole("searchbox", { name: "搜尋獎學金" }), "法國");
  await userEvent.click(screen.getByRole("button", { name: "找獎學金" }));

  await waitFor(() => expect(decodeURIComponent(currentUrl() ?? "")).toBe("/scholarships?q=法國"));
});

test("首頁只列開放申請中的獎學金，截止日近的在前", async () => {
  const late = sampleRow({ id: 1, name: "Closes In March", next_deadline: "2027-03-31T09:59:00Z" });
  const soon = sampleRow({ id: 2, name: "Closes In January", next_deadline: "2027-01-08T09:59:00Z" });
  const calls = fakeBackend({ "/api/auth/me": visitor, "/api/scholarships": listOf(late, soon) });
  await openApp("/");

  await screen.findByRole("link", { name: "Closes In March" });
  expect(screen.getAllByRole("heading", { level: 3 }).map((heading) => heading.textContent)).toEqual(["Closes In January", "Closes In March"]);
  expect(calls).toContain("/api/scholarships?open_only=true");
});

test("舊的列表網址（首頁加篩選參數）會轉到列表頁", async () => {
  fakeBackend({ "/api/auth/me": visitor, "/api/scholarships": listOf() });
  await openApp("/?open=1&degree=master");

  await waitFor(() => expect(currentUrl()).toBe("/scholarships?open=1&degree=master"));
});

test("「回列表」的連結都連到列表頁，不是首頁", async () => {
  fakeBackend({ "/api/auth/me": visitor, "/api/scholarships/7": sampleDetail });
  await openApp("/scholarships/7"); // 直接打開詳細頁的網址（不是從列表點進來）
  expect((await screen.findByRole("link", { name: /回列表/ })).getAttribute("href")).toBe("/scholarships");
  cleanup();

  fakeBackend({ "/api/auth/me": visitor });
  await openApp("/no-such-page");
  expect((await screen.findByRole("link", { name: "回獎學金列表" })).getAttribute("href")).toBe("/scholarships");
});
