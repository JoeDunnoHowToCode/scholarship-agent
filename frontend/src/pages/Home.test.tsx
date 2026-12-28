import { cleanup, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";

import { currentUrl, fakeBackend, listOf, openApp, sampleDetail, sampleRow, visitor } from "@/test/app";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

test("首頁只有一個 h1、大圖是裝飾、大標下方沒有說明句、有搜尋框", async () => {
  fakeBackend({ "/api/auth/me": visitor, "/api/scholarships": listOf() });
  await openApp("/");

  const headings = await screen.findAllByRole("heading", { level: 1 });
  expect(headings).toHaveLength(1);
  const title = headings[0];
  expect(title.textContent?.trim().length).toBeGreaterThan(0);
  const hero = title.closest("section")!;
  const drawings = [...hero.querySelectorAll("svg")];
  expect(drawings.length).toBeGreaterThan(0);
  expect(drawings.every((svg) => svg.getAttribute("aria-hidden") === "true")).toBe(true);
  // 大標後面直接接搜尋框（或包著搜尋框的區塊），中間沒有說明句段落
  expect(title.nextElementSibling?.tagName === "FORM" || Boolean(title.nextElementSibling?.querySelector("form"))).toBe(true);
  expect(screen.getByRole("searchbox", { name: "搜尋獎學金" })).toBeTruthy();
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
