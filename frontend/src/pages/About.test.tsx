import { cleanup, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";

import { FEEDBACK_FORM_URL } from "@/lib/site";
import { currentUrl, fakeBackend, listOf, openApp, visitor } from "@/test/app";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

test("訪客從導覽打開「關於」，看到三段說明", async () => {
  fakeBackend({ "/api/auth/me": visitor, "/api/scholarships": listOf() });
  await openApp("/scholarships");
  await userEvent.click(await screen.findByRole("link", { name: "關於" }));
  expect(currentUrl()).toBe("/about");
  expect(screen.getByRole("heading", { level: 1, name: "關於這個網站" })).toBeTruthy();
  expect(screen.getAllByRole("heading", { level: 2 }).map((heading) => heading.textContent)).toEqual(["這個網站是什麼", "資料從哪裡來", "怎麼核對"]);
  expect(screen.getByRole("link", { name: "關於" }).getAttribute("aria-current")).toBe("page");
});

test("「關於」沒有登入字樣，也不呼叫需要登入的 API", async () => {
  const calls = fakeBackend({ "/api/auth/me": visitor });
  await openApp("/about");
  await screen.findByRole("heading", { name: "關於這個網站" });
  expect(document.body.textContent).not.toMatch(/登入|管理員/);
  expect(calls).toEqual(["/api/auth/me"]);
});

test("「關於」頁的回報連結指向同一份表單，不帶預填參數", async () => {
  fakeBackend({ "/api/auth/me": visitor });
  await openApp("/about");
  await screen.findByRole("heading", { name: "關於這個網站" });
  const link = screen.getByRole("link", { name: "這份表單" });
  expect(link.getAttribute("href")).toBe(FEEDBACK_FORM_URL);
  expect(new URL(link.getAttribute("href") ?? "").search).toBe("");
  expect(link.getAttribute("target")).toBe("_blank");
  expect(link.getAttribute("rel")).toBe("noreferrer");
});
