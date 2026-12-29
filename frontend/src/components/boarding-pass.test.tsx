import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { BoardingPass } from "@/components/boarding-pass";
import { SITE_NAME } from "@/lib/site";

type Row = Schemas["ScholarshipRow"];

const eiffel: Row = {
  id: 7,
  name: "Eiffel Excellence Scholarship",
  provider: "Campus France",
  countries: [{ code: "FR", name: "法國" }],
  degrees: ["master", "phd"],
  status: "active",
  stale: false,
  next_deadline: "2027-01-08T09:59:00Z",
  deadline_line: "2026-10-01 → 2027-01-08（開放中）",
  no_date_text: null,
  score: 86,
  category: null,
  group: "pass",
  time_reason: null,
  unclear: ["time"],
  failed: [],
  amount_headline: "每月 €1,200 起",
  official_url: null,
  has_unseen_changes: true,
  funding_level: "living",
};

const show = (row: Row, isAdmin = false) =>
  render(
    <MemoryRouter>
      <BoardingPass row={row} isAdmin={isAdmin} />
    </MemoryRouter>,
  );
// 卡片上的膠囊標籤，照畫面順序
const badges = () => [...document.querySelectorAll('[data-slot="badge"]')].map((badge) => badge.textContent);
const text = () => document.body.textContent ?? "";

beforeEach(() => {
  // 把「今天」固定在台灣時間 2026-12-16，「剩幾天」才算得出固定的數字；只換掉時鐘，計時器照常
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-12-16T04:00:00Z"));
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

test("卡片寫出去哪裡、名稱、學位、機構、金額、截止日與剩幾天", () => {
  show(eiffel);

  expect(text()).toContain("台灣 → 法國");
  expect(screen.getByRole("link", { name: "Eiffel Excellence Scholarship" }).getAttribute("href")).toBe("/scholarships/7");
  expect(badges()).toEqual(["碩士", "博士"]);
  expect(screen.getByRole("heading", { level: 3 }).nextElementSibling?.textContent).toBe("Campus France");
  expect(text()).toContain("每月 €1,200 起");
  expect(text()).toContain("申請截止");
  expect(text()).toContain("2027-01-08");
  expect(text()).toContain("剩 23 天");
});

test("有短名時標題用短名，沒有時用原名；兩種都連到詳細頁", () => {
  show({ ...eiffel, short_name: "Eiffel (Master & PhD)" });
  expect(screen.getByRole("link").textContent).toBe("Eiffel (Master & PhD)");
  expect(screen.getByRole("link").getAttribute("href")).toBe("/scholarships/7");
  expect(text()).not.toContain("Eiffel Excellence Scholarship");
  cleanup();

  show({ ...eiffel, short_name: null });
  expect(screen.getByRole("link").textContent).toBe("Eiffel Excellence Scholarship");
});

test("不只一個國家時寫「歐洲多國」", () => {
  show({ ...eiffel, countries: [{ code: "FR", name: "法國" }, { code: "DE", name: "德國" }] });

  expect(text()).toContain("台灣 → 歐洲多國");
});

test("今天就是截止日時寫「今天截止」，已截止的不倒數", () => {
  show({ ...eiffel, deadline_line: "2026-10-01 → 2026-12-16（開放中）" });
  expect(text()).toContain("今天截止");
  cleanup();

  show({ ...eiffel, deadline_line: "2026-09-01 → 2026-11-30（已截止）" });
  expect(text()).toContain("已截止");
  expect(text()).not.toContain("剩");
});

test("沒有申請日期時寫出原因，不寫剩幾天", () => {
  show({ ...eiffel, next_deadline: null, deadline_line: null, no_date_text: "不用另外申請：符合條件就自動給" });

  expect(text()).toContain("不用另外申請：符合條件就自動給");
  expect(text()).not.toContain("剩");
});

test("訪客的卡片沒有適合度、待確認項目與變更標記", () => {
  show(eiffel, false);

  expect(text()).not.toContain("適合度");
  expect(text()).not.toContain("待確認");
  expect(text()).not.toContain("有變更");
});

test("管理員的卡片有適合度、待確認的項目與「有變更」", () => {
  show(eiffel, true);

  expect(text()).toContain("適合度");
  expect(screen.getByText("86 分")).toBeTruthy();
  expect(text()).toContain("時間待確認");
  expect(text()).toContain("有變更");
});

test("入學後才能申請的補助與學費折扣在卡片上有標籤；一般獎學金沒有", () => {
  show({ ...eiffel, award_type: "after_enrolment" });
  expect(screen.getByText("入學後才能申請")).toBeTruthy();
  cleanup();

  show({ ...eiffel, award_type: "discount" });
  expect(screen.getByText("學費折扣")).toBeTruthy();
  cleanup();

  show({ ...eiffel, award_type: null });
  expect(text()).not.toMatch(/入學後才能申請|學費折扣/);
});

test("適用範圍是膠囊，不寫綁在誰身上；不確定或還沒判斷的不顯示", () => {
  const tieBadge = (tie: Row["tie"]) => {
    show({ ...eiffel, degrees: [], tie, tie_owner: "University of Bath" });
    const found = badges();
    expect(text()).not.toContain("University of Bath");
    cleanup();
    return found;
  };

  expect([tieBadge("school"), tieBadge("programme"), tieBadge("portable")]).toEqual([["限該校"], ["限該學程"], ["可帶去多所學校"]]);
  expect([tieBadge("unclear"), tieBadge(null)]).toEqual([[], []]);
});

test("資料過舊、已封存、入學後才能申請的標籤和學位、適用範圍一起顯示；管理員另外看到待確認", () => {
  const row: Row = { ...eiffel, tie: "school", stale: true, status: "archived", award_type: "after_enrolment" };
  const everyone = ["碩士", "博士", "限該校", "入學後才能申請", "最近一次截止日在兩年前，官網可能沒更新", "已封存"];
  show(row);
  expect(badges()).toEqual(everyone);
  cleanup();

  show(row, true);
  expect(badges()).toEqual([...everyone, "時間待確認"]);
});

test("補助那一行一定有字：金額旁加標籤；沒有金額時寫金額請看官網", () => {
  show({ ...eiffel, degrees: [], funding_level: "full_living" });
  expect(text()).toContain("每月 €1,200 起");
  expect(badges()).toEqual(["全額含生活費"]);
  cleanup();

  show({ ...eiffel, degrees: [], funding_level: "unknown", amount_headline: null });
  expect(screen.getByText("金額請看官網")).toBeTruthy();
  expect(badges()).toEqual([]);
});

test("卡片上不重複寫站名（網頁左上角已經有了）", () => {
  show(eiffel);
  expect(text()).not.toContain(SITE_NAME);
});
