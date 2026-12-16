import { cleanup, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { fakeBackend, openApp, owner, sampleDetail, visitor } from "@/test/app";

// 詳細頁（ADR-158：一頁捲到底，沒有頁籤）。固定在台灣時間 2026-12-16，「剩幾天」才不會每天變
beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-12-16T04:00:00Z") });
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

type Detail = Schemas["ScholarshipDetail"];

async function openDetail(change: Partial<Detail>, who = visitor, url = "/scholarships/7") {
  const calls = fakeBackend({
    "/api/auth/me": who,
    "/api/scholarships/7": { ...sampleDetail, ...change },
    "/api/scholarships/7/seen": {},
  });
  await openApp(url);
  await screen.findByRole("heading", { level: 1 });
  return calls;
}

test("頁首寫去哪裡、名稱、機構與學位；摘要卡寫金額、截止日、怎麼申請、官方網站、上次核對日期", async () => {
  await openDetail({
    name: "Sample Excellence Scholarship",
    name_zh: "範例卓越獎學金",
    degrees: ["master", "phd"],
    amount_headline: "每月 €1,200 起",
    deadline_line: "2026-10-01 → 2027-01-08（開放中）",
    how_to_apply: "after_offer",
    official_url: "https://www.example.org/apply",
    last_verified_at: "2026-12-14T02:00:00Z",
  });

  expect(screen.getByRole("heading", { level: 1, name: "Sample Excellence Scholarship" })).toBeTruthy();
  expect(screen.getByText("台灣 → 法國")).toBeTruthy();
  expect(screen.getByText(/範例機構 · 碩士、博士/)).toBeTruthy();

  const summary = within(screen.getByRole("region", { name: "重點" }));
  expect(summary.getByText("每月 €1,200 起")).toBeTruthy();
  expect(summary.getByText("2027-01-08")).toBeTruthy();
  expect(summary.getByText("剩 23 天")).toBeTruthy();
  expect(summary.getByText("先拿到入學許可，再另外申請獎學金")).toBeTruthy();
  expect(summary.getByRole("link", { name: /前往官方網站/ }).getAttribute("href")).toBe("https://www.example.org/apply");
  expect(summary.getByText("上次核對 2026-12-14")).toBeTruthy();
});

test("摘要卡：沒有申請日期時寫原因，不寫「剩幾天」", async () => {
  await openDetail({ deadline_line: null, no_date_text: "不用另外申請：符合條件就自動給" });
  const summary = within(screen.getByRole("region", { name: "重點" }));
  expect(summary.getByText("不用另外申請：符合條件就自動給")).toBeTruthy();
  expect(summary.queryByText(/剩 \d+ 天/)).toBeNull();
});
