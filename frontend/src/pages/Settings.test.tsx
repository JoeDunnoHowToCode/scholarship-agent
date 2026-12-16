import { cleanup, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { fakeBackend, openApp, owner } from "@/test/app";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const settings: Schemas["SettingsOut"] = {
  notify_threshold: 60,
  monthly_cap_ntd: 500,
  cap_limit_ntd: 7000,
  breaker: { open: false, reason: null, opened_at: null },
};
const source = (id: number, name: string, enabled: boolean): Schemas["AgentSourceOut"] => ({
  id,
  name,
  url: `https://www.example.org/${id}`,
  status: "approved",
  enabled,
  review_note: null,
  created_at: "2026-12-01T00:00:00Z",
  decided_at: null,
  scholarships: 2,
});
const base = {
  "/api/auth/me": owner,
  "/api/settings": settings,
  "/api/settings/review": [],
  "/api/discovery/sources": [source(1, "範例大學", true), source(2, "範例基金會", false)],
};

test("每個網站的開關旁邊有文字寫目前狀態", async () => {
  fakeBackend(base);
  await openApp("/settings");
  const rows = await screen.findAllByRole("listitem");
  const rowOf = (name: string) => within(rows.find((row) => row.textContent?.includes(name)) as HTMLElement);
  const on = rowOf("範例大學");
  expect(on.getByRole("switch", { name: "檢查範例大學" }).getAttribute("aria-checked")).toBe("true");
  expect(on.getByText("檢查中")).toBeTruthy();
  const off = rowOf("範例基金會");
  expect(off.getByRole("switch", { name: "檢查範例基金會" }).getAttribute("aria-checked")).toBe("false");
  expect(off.getByText("已停用")).toBeTruthy();
});

test("AI 暫停時寫出時間、原因與怎麼恢復", async () => {
  fakeBackend({ ...base, "/api/settings": { ...settings, breaker: { open: true, reason: "達到每月上限", opened_at: "2026-12-16T00:00:00Z" } } });
  await openApp("/settings");
  const card = within(await screen.findByRole("region", { name: "AI 自動暫停" }));
  expect(card.getByText("暫停中")).toBeTruthy();
  expect(card.getByText(/從 2026\/12\/16.08:00 起暫停：達到每月上限/)).toBeTruthy();
  expect(card.getByRole("button", { name: "處理好了，恢復 AI" })).toBeTruthy();
});

test("設定存檔失敗時說明原因", async () => {
  fakeBackend({ ...base, "PUT /api/settings": undefined });
  await openApp("/settings");
  await userEvent.click(await screen.findByRole("button", { name: "存檔" }));
  expect((await screen.findByRole("alert")).textContent).toContain("沒有存檔");
});
