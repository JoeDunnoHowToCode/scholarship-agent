import { cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { Schemas } from "@/api/client";
import * as site from "@/lib/site";
import { currentUrl, fakeBackend, openApp, owner, sampleDetail, visitor } from "@/test/app";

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

// 名稱那一區的膠囊標籤，照畫面順序
const headerBadges = () => {
  const header = screen.getByRole("heading", { level: 1 }).closest("header")!;
  return [...header.querySelectorAll('[data-slot="badge"]')].map((badge) => badge.textContent);
};

test("頁首寫去哪裡、名稱、機構與學位；摘要卡寫金額、截止日、怎麼申請、官方網站、上次核對日期", async () => {
  await openDetail({
    name: "Sample Excellence Scholarship",
    degrees: ["master", "phd"],
    amount_headline: "每月 €1,200 起",
    deadline_line: "2026-10-01 → 2027-01-08（開放中）",
    how_to_apply: "after_offer",
    official_url: "https://www.example.org/apply",
    last_verified_at: "2026-12-14T02:00:00Z",
  });

  expect(screen.getByRole("heading", { level: 1, name: "Sample Excellence Scholarship" })).toBeTruthy();
  expect(screen.getByText("台灣 → 法國")).toBeTruthy();
  expect(headerBadges()).toEqual(["碩士", "博士"]);
  expect(screen.getByText("範例機構")).toBeTruthy();

  const summary = within(screen.getByRole("region", { name: "重點" }));
  expect(summary.getByText("每月 €1,200 起")).toBeTruthy();
  expect(summary.getByText("2027-01-08")).toBeTruthy();
  expect(summary.getByText("剩 23 天")).toBeTruthy();
  expect(summary.getByText("先拿到入學許可，再另外申請獎學金")).toBeTruthy();
  expect(summary.getByRole("link", { name: /前往官方網站/ }).getAttribute("href")).toBe("https://www.example.org/apply");
  expect(summary.getByText("上次核對 2026-12-14")).toBeTruthy();
});

test("和入學申請一起申請的，提醒可能要勾選或附文件，不說「不用另外申請」（issue #171）", async () => {
  await openDetail({ how_to_apply: "with_admission" });
  const summary = within(screen.getByRole("region", { name: "重點" }));
  expect(
    summary.getByText("和入學申請一起申請；申請表裡可能要勾選獎學金或多附文件，送出前先看官網"),
  ).toBeTruthy();
  expect(screen.queryByText(/不用另外申請/)).toBeNull();
});

test("摘要卡：沒有申請日期時寫原因，不寫「剩幾天」", async () => {
  await openDetail({ deadline_line: null, no_date_text: "不用另外申請：符合條件就自動給" });
  const summary = within(screen.getByRole("region", { name: "重點" }));
  expect(summary.getByText("不用另外申請：符合條件就自動給")).toBeTruthy();
  expect(summary.queryByText(/剩 \d+ 天/)).toBeNull();
});

test("頁首標出入學後才能申請、學費折扣，並各用一句話說明；一般獎學金都沒有", async () => {
  const afterEnrolment = "這筆要先入學成為在校生才能申請，申請入學時還拿不到";
  const discount = "這是學費折扣（例如提早繳費、校友或推薦），不是另外審核的獎學金";

  await openDetail({ award_type: "after_enrolment" });
  expect(screen.getByText("入學後才能申請")).toBeTruthy();
  expect(screen.getByText(afterEnrolment)).toBeTruthy();
  cleanup();

  await openDetail({ award_type: "discount" });
  expect(screen.getByText("學費折扣")).toBeTruthy();
  expect(screen.getByText(discount)).toBeTruthy();
  cleanup();

  await openDetail({ award_type: null });
  expect(document.body.textContent).not.toMatch(/入學後才能申請|學費折扣|成為在校生/);
});

const cycle = (change: Partial<Schemas["CycleOut"]>): Schemas["CycleOut"] => ({
  description: "2026-10-01 → 2027-01-08（開放中）",
  intake: null,
  label: null,
  opens_at: "2026-09-30T16:00:00Z",
  closes_at: "2027-01-08T15:59:00Z",
  timezone: "Europe/Paris",
  timezone_assumed: true,
  status: "open",
  estimated: false,
  nationality_scope: "all",
  nationalities: [],
  funding: "any",
  evidence: null,
  verification: "supported",
  ...change,
});
const score: Schemas["ScoreOut"] = {
  category: "Sample Scholarship",
  total: 86,
  cap: null,
  checks: { nationality: { result: "pass", reason: "範例理由甲" }, time: { result: "unclear", reason: "範例理由乙" } },
  sub_scores: { field: { score: 8, reason: "範例理由丙" } },
  unclear: ["time"],
  failed: [],
  computed_at: "2026-12-15T00:00:00Z",
};
const headings = () => screen.getAllByRole("heading", { level: 2 }).map((heading) => heading.textContent);

// jsdom 不會真的捲動；記下「捲到哪一個元素」
function watchScroll() {
  const scrolledTo: string[] = [];
  Element.prototype.scrollIntoView = function () {
    scrolledTo.push(this.id);
  };
  return scrolledTo;
}

test("訪客：沒有頁籤，各區塊照順序都在同一頁，沒有適合度與變更紀錄", async () => {
  await openDetail({ scores: [score], changes: [{ changed_at: "2026-12-10T00:00:00Z", text: "範例變更", unseen: false }] });
  expect(headings()).toEqual(["申請時間", "補助內容", "資格", "要交的文件", "原文出處"]);
  expect(screen.queryByRole("tab")).toBeNull();
  expect(document.body.textContent).not.toMatch(/適合度|範例變更/);
  // 沒有要交的文件時說明，不留空白
  expect(screen.getByText("原文沒有列出要交的文件，請看官方網站。")).toBeTruthy();
});

test("管理員：多了「你的適合度」與「變更紀錄」，每一項都用文字寫符合或待確認", async () => {
  await openDetail({ scores: [score], changes: [{ changed_at: "2026-12-10T00:00:00Z", text: "範例變更", unseen: false }] }, owner);
  expect(headings()).toEqual(["你的適合度", "申請時間", "補助內容", "資格", "要交的文件", "變更紀錄", "原文出處"]);
  const fit = within(screen.getByRole("region", { name: "你的適合度" }));
  expect(fit.getByText("86")).toBeTruthy();
  expect(fit.getAllByRole("listitem").map((item) => item.textContent)).toEqual([
    expect.stringMatching(/符合.*國籍/),
    expect.stringMatching(/待確認.*時間/),
    expect.stringMatching(/8 \/ 10.*領域契合/),
  ]);
  expect(screen.getByText(/範例變更/)).toBeTruthy();
});

test("按跳轉鈕會捲到那一區；按過之後「回列表」仍然回到列表", async () => {
  const scrolledTo = watchScroll();
  await openDetail({});
  const jump = within(screen.getByRole("navigation", { name: "本頁內容" }));
  expect(jump.getAllByRole("link").map((link) => link.textContent)).toEqual(["申請時間", "補助", "資格", "文件", "原文"]);
  await userEvent.click(jump.getByRole("link", { name: "補助" }));
  expect(scrolledTo).toEqual(["money"]);
  expect(screen.getByRole("link", { name: /回列表/ }).getAttribute("href")).toBe("/scholarships");
});

test("舊通知裡的 ?tab=score 網址會捲到「你的適合度」", async () => {
  const scrolledTo = watchScroll();
  await openDetail({ scores: [score] }, owner, "/scholarships/7?tab=score");
  expect(scrolledTo).toEqual(["fit"]);
});

test("已截止的申請期收在「過去的申請期」裡", async () => {
  await openDetail({ cycles: [cycle({}), cycle({ description: "2025-10-01 → 2026-01-08（已截止）", status: "closed" })] });
  const time = within(screen.getByRole("region", { name: "申請時間" }));
  const past = time.getByText("過去的申請期（1）").closest("details");
  expect(past?.open).toBe(false);
  expect(past?.textContent).toContain("2025-10-01 → 2026-01-08");
  expect(past?.textContent).not.toContain("2026-10-01 → 2027-01-08");
});

test("管理員打開有未讀變更的獎學金，會標成已讀一次；訪客不會", async () => {
  const calls = await openDetail({ has_unseen_changes: true }, owner);
  await waitFor(() => expect(calls.filter((url) => url.endsWith("/seen"))).toHaveLength(1));
  cleanup();
  const visitorCalls = await openDetail({ has_unseen_changes: true });
  expect(visitorCalls.filter((url) => url.endsWith("/seen"))).toHaveLength(0);
});

test("原文引用：核對沒通過的直接放在那一項旁邊，其餘集中在「原文出處」，只先顯示第一段", async () => {
  await openDetail({
    cycles: [cycle({ evidence: "Applications close on 8 January 2027." })],
    nationality_check: "not_supported",
    nationality_evidence: "Open to some nationalities.",
    degrees_check: "supported",
    degrees_evidence: "Master and PhD students may apply.",
    how_to_apply: "separate",
    how_to_apply_check: "supported",
    how_to_apply_evidence: "Master and PhD students may apply.", // 和學位是同一句：合併成一段
  });
  const eligibility = within(screen.getByRole("region", { name: "資格" }));
  expect(eligibility.getByText("附上的原文不足以確認這一項，請看下面的原文")).toBeTruthy();
  expect(eligibility.getByText(/Open to some nationalities/)).toBeTruthy();
  expect(eligibility.queryByText(/Master and PhD students/)).toBeNull();

  const source = within(screen.getByRole("region", { name: "原文出處" }));
  expect(source.getByText(/Applications close on 8 January 2027/).closest("details")).toBeNull();
  expect(source.getByText("已核對 · 申請時間")).toBeTruthy();
  const rest = source.getByText("其他 1 段原文").closest("details");
  expect(rest?.open).toBe(false);
  expect(rest?.textContent).toContain("Master and PhD students may apply.");
  expect(rest?.textContent).toContain("已核對 · 可讀學位、申請方式");
  expect(source.queryByText(/Open to some nationalities/)).toBeNull();
});

test("原文引用：沒有核對結果的不寫「已核對」", async () => {
  await openDetail({
    requirements: [{ doc_type: "cv", details: null, required: true, count: null, category: null, evidence: "Please attach a CV." }],
  });
  const source = within(screen.getByRole("region", { name: "原文出處" }));
  expect(source.getByText("文件：履歷")).toBeTruthy();
  expect(source.queryByText(/已核對/)).toBeNull();
});

test("綁學校的卡列出「同校的其他獎學金」，每張都連到它的詳細頁", async () => {
  await openDetail({
    tie: "school",
    siblings: [
      { id: 8, name: "Bath Global Excellence Scholarship" },
      { id: 9, name: "Bath Alumni Discount" },
    ],
  });

  const section = within(screen.getByRole("heading", { name: "同校的其他獎學金" }).parentElement!);
  expect(section.getByRole("link", { name: "Bath Global Excellence Scholarship" }).getAttribute("href")).toBe("/scholarships/8");
  expect(section.getByRole("link", { name: "Bath Alumni Discount" }).getAttribute("href")).toBe("/scholarships/9");
});

test("綁學程的卡寫「同學程的其他獎學金」；沒有其他卡時整區不出現", async () => {
  await openDetail({ tie: "programme", siblings: [{ id: 8, name: "Partial grant" }] });
  expect(screen.getByRole("heading", { name: "同學程的其他獎學金" })).toBeTruthy();
  cleanup();

  await openDetail({ tie: "programme", siblings: [] });
  expect(screen.queryByRole("heading", { name: /其他獎學金/ })).toBeNull();
});

test("打開線索卡時，後端給的是官網那張：網址換成官網那張的", async () => {
  fakeBackend({ "/api/auth/me": visitor, "/api/scholarships/9": { ...sampleDetail, id: 7 }, "/api/scholarships/7": sampleDetail });
  await openApp("/scholarships/9");
  await screen.findByRole("heading", { level: 1 });
  await waitFor(() => expect(currentUrl()).toBe("/scholarships/7"));
});

test("獎學金已截止、只剩自費生的申請期時，申請時間先寫「這一屆已截止」（issue #170）", async () => {
  await openDetail({
    deadline_line: null,
    no_date_text: "這一屆已截止",
    cycles: [
      cycle({ description: "2026-10-01 → 2026-12-01（已截止）", status: "closed", funding: "scholarship" }),
      cycle({ description: "2026-10-01 → 2027-04-15（自費入學開放中）", funding: "self_funded" }),
    ],
  });
  const time = within(screen.getByRole("region", { name: "申請時間" }));
  expect(time.getByText("這一屆已截止")).toBeTruthy();
});

test("膠囊和卡片一樣：學位、適用範圍、類型、資料過舊、已封存；不寫綁在誰身上", async () => {
  await openDetail({ tie: "programme", tie_owner: "Global MINDS", award_type: "discount", stale: true, status: "archived" });
  expect(headerBadges()).toEqual(["碩士", "限該學程", "學費折扣", "最近一次截止日在兩年前，官網可能沒更新", "已封存"]);
  expect(document.body.textContent).not.toContain("Global MINDS");
});

test("摘要卡的補助文字和卡片一樣；沒有金額時寫金額請看官網", async () => {
  await openDetail({ funding_level: "full_living", amount_headline: "每月 1,400 EUR" });
  const summary = () => within(screen.getByRole("region", { name: "重點" }));
  expect(summary().getByText("每月 1,400 EUR")).toBeTruthy();
  expect(summary().getByText("全額含生活費")).toBeTruthy();
  cleanup();

  await openDetail({ funding_level: "unknown", amount_headline: null });
  expect(summary().getByText("金額請看官網")).toBeTruthy();
});

test("有短名時 h1 與分頁標題用短名，下面列完整原名；沒有短名或和原名相同時不重複", async () => {
  const name = "Eiffel Excellence Scholarship Programme of the French Ministry";
  await openDetail({ name, short_name: "Eiffel Excellence" });
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Eiffel Excellence");
  expect(document.title.startsWith("Eiffel Excellence · ")).toBe(true);
  expect(screen.getByText(name)).toBeTruthy();
  cleanup();

  for (const short_name of [name, null]) {
    await openDetail({ name, short_name });
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe(name);
    expect(document.title.startsWith(`${name} · `)).toBe(true);
    expect(screen.getAllByText(name, { selector: "header *" })).toHaveLength(1);
    cleanup();
  }
});

test("詳細頁也有分享按鈕", async () => {
  await openDetail({ name: "Sample Scholarship", short_name: "Sample" });
  expect(screen.getAllByRole("button", { name: /分享.*Sample/ })).toHaveLength(1);
});

test("詳細頁的回報連結帶入這一筆的完整網址與正確編碼，開新分頁並有 rel=noreferrer", async () => {
  await openDetail({ official_url: "https://www.example.org/apply" }, visitor, "/scholarships/7?q=germany#source");
  const source = within(screen.getByRole("region", { name: "原文出處" }));
  const link = source.getByRole("link", { name: "資料有錯？告訴我們" });
  expect(link.getAttribute("target")).toBe("_blank");
  expect(link.getAttribute("rel")).toBe("noreferrer");

  const pageUrl = `${window.location.origin}/scholarships/7`;
  const href = link.getAttribute("href") ?? "";
  const parsed = new URL(href);
  expect(`${parsed.origin}${parsed.pathname}`).toBe(site.FEEDBACK_FORM_URL);
  expect([...parsed.searchParams.keys()]).toEqual(["usp", site.FEEDBACK_URL_ENTRY]);
  expect(parsed.searchParams.get("usp")).toBe("pp_url");
  expect(parsed.searchParams.get(site.FEEDBACK_URL_ENTRY)).toBe(pageUrl);
  expect(href).toContain(`${site.FEEDBACK_URL_ENTRY}=${encodeURIComponent(pageUrl)}`);
});

test("沒有官方網址時，原文出處仍顯示回報連結並帶入這一筆的完整網址", async () => {
  await openDetail({ official_url: null });
  const source = within(screen.getByRole("region", { name: "原文出處" }));
  const link = source.getByRole("link", { name: "資料有錯？告訴我們" });
  expect(link.getAttribute("target")).toBe("_blank");
  expect(link.getAttribute("rel")).toBe("noreferrer");

  const parsed = new URL(link.getAttribute("href") ?? "");
  expect(`${parsed.origin}${parsed.pathname}`).toBe(site.FEEDBACK_FORM_URL);
  expect(parsed.searchParams.get("usp")).toBe("pp_url");
  expect(parsed.searchParams.get(site.FEEDBACK_URL_ENTRY)).toBe(`${window.location.origin}/scholarships/7`);
});

// jsdom 不會真的排版，所以這裡檢查「保留換行」的樣式有沒有套在文字上（issue #207）
test("語言、其他資格、包含的文字有換行時，照換行分行顯示", async () => {
  await openDetail({
    language_requirements: "IELTS 6.5\nTOEFL 90",
    other_eligibility: "大學畢業\n工作兩年",
    coverage: "學費全免\n每月生活費",
  });

  for (const text of ["IELTS 6.5\nTOEFL 90", "大學畢業\n工作兩年", "學費全免\n每月生活費"]) {
    // 預設會把換行併成空白再比對，這裡要原樣比對
    const element = screen.getByText(text, { normalizer: (raw) => raw });
    expect(element.classList.contains("whitespace-pre-line"), `「${text}」沒有保留換行`).toBe(true);
  }
});
