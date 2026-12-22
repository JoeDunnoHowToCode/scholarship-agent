import { cleanup, screen, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

import { fakeBackend, openApp, owner, visitor } from "@/test/app";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const LOGS = {
  "/api/costs": { month_ntd: 1, cap_ntd: 500, by_feature: [], by_day: [] },
  "/api/agent-runs": [],
  "/api/search-misses": [],
};

test("管理員在紀錄頁看到還沒分類的領域寫法與筆數", async () => {
  fakeBackend({ ...LOGS, "/api/auth/me": owner, "/api/field-tags/unmapped": [{ writing: "imaging", count: 3 }, { writing: "zymurgy", count: 1 }] });
  await openApp("/logs");

  const section = await screen.findByRole("region", { name: "還沒分類的領域寫法" });
  const rows = await within(section).findAllByRole("listitem");
  expect(rows.map((row) => row.textContent)).toEqual(["imaging3 筆", "zymurgy1 筆"]);
});

test("全部都分類好時有說明", async () => {
  fakeBackend({ ...LOGS, "/api/auth/me": owner, "/api/field-tags/unmapped": [] });
  await openApp("/logs");

  expect(await screen.findByText("目前的寫法都有分類了。")).toBeTruthy();
});

test("訪客開紀錄頁網址，看不到這一區，也不會去問後端", async () => {
  const calls = fakeBackend({ ...LOGS, "/api/auth/me": visitor, "/api/field-tags/unmapped": [{ writing: "imaging", count: 3 }] });
  await openApp("/logs");

  expect(await screen.findByRole("heading", { name: "找不到這個頁面" })).toBeTruthy();
  expect(screen.queryByText("還沒分類的領域寫法")).toBeNull();
  expect(calls).not.toContain("/api/field-tags/unmapped");
});
