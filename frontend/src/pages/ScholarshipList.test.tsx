import { cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";

import { taipeiDate } from "@/lib/trip";
import { currentUrl, fakeBackend, listOf, openApp, owner, sampleRow, visitor, type Row } from "@/test/app";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const cardNames = () => screen.getAllByRole("heading", { level: 3 }).map((heading) => heading.textContent);

// 台灣日期的今天往後加幾天，例如 2027-01-08
const day = (days: number) => taipeiDate(new Date(Date.now() + days * 86_400_000));
// 一筆「剩 days 天截止」的獎學金；days 是 null 代表沒有截止日，負數代表已截止
const closing = (name: string, days: number | null, change: Partial<Row> = {}) =>
  sampleRow({
    id: [...name].reduce((sum, letter) => sum * 31 + letter.charCodeAt(0), 0) % 1_000_003,
    name,
    next_deadline: days === null || days < 0 ? null : `${day(days)}T09:59:00Z`,
    deadline_line: days === null ? null : `${day(-90)} → ${day(days)}（${days < 0 ? "已截止" : "開放中"}）`,
    ...change,
  });
const chosenSort = () => within(screen.getByRole("group", { name: "排序" })).getByRole("button", { pressed: true }).textContent;

// 篩選與排序的選單：menu 找選單，pick 選一個選項，optionsOf 列出所有選項
const menu = (name: string) => screen.getByRole("combobox", { name });
async function pick(name: string, option: string) {
  await userEvent.click(menu(name));
  await userEvent.click(await screen.findByRole("option", { name: option }));
  await waitFor(() => expect(screen.queryByRole("listbox")).toBeNull());
}
async function optionsOf(name: string) {
  await userEvent.click(menu(name));
  const options = (await screen.findAllByRole("option")).map((option) => option.textContent);
  await userEvent.keyboard("{Escape}");
  await waitFor(() => expect(screen.queryByRole("listbox")).toBeNull());
  return options;
}

test("按篩選鈕會帶著條件重新查詢，選中的鈕標成已按下", async () => {
  const calls = fakeBackend({ "/api/auth/me": visitor, "/api/scholarships": listOf(sampleRow({ name: "Alpha Grant" })) });
  await openApp("/scholarships");

  // issue #113：沒有參數時「只看開放中」預設是開的，按一下變成關
  const openOnly = await screen.findByRole("button", { name: "只看開放中" });
  expect(openOnly.getAttribute("aria-pressed")).toBe("true");
  await userEvent.click(openOnly);
  await pick("學位", "碩士");

  expect(openOnly.getAttribute("aria-pressed")).toBe("false");
  expect(menu("學位").textContent).toBe("學位：碩士");
  await waitFor(() => expect(calls).toContain("/api/scholarships?degree=master"));
});

test("管理員可以改成依截止日排序", async () => {
  const far = sampleRow({ id: 1, name: "Far But Fits", score: 90, group: "pass", next_deadline: "2027-03-31T09:59:00Z" });
  const soon = sampleRow({ id: 2, name: "Soon But Weak", score: 60, group: "pass", next_deadline: "2027-01-08T09:59:00Z" });
  fakeBackend({ "/api/auth/me": owner, "/api/scholarships": listOf(far, soon) });
  await openApp("/scholarships");

  await screen.findByRole("link", { name: "Far But Fits" });
  expect(cardNames()).toEqual(["Far But Fits", "Soon But Weak"]);
  await userEvent.click(screen.getByRole("button", { name: "即將截止" }));

  expect(cardNames()).toEqual(["Soon But Weak", "Far But Fits"]);
});

test("訪客預設依截止日排序，沒有截止日與已截止的在後；看不到「依適合度」", async () => {
  fakeBackend({
    "/api/auth/me": visitor,
    "/api/scholarships": listOf(closing("No Date", null), closing("Ended", -1), closing("Later", 60), closing("Soon", 5)),
  });
  await openApp("/scholarships");

  await screen.findByRole("link", { name: "Soon" });
  expect(cardNames().slice(0, 2)).toEqual(["Soon", "Later"]);
  expect(cardNames().slice(2).sort()).toEqual(["Ended", "No Date"]);
  expect(chosenSort()).toBe("即將截止");
  expect(screen.queryByRole("button", { name: "依適合度" })).toBeNull();
});

test("補助額度：依等級排，兩種有生活費的同級，同級依截止日", async () => {
  fakeBackend({
    "/api/auth/me": visitor,
    "/api/scholarships": listOf(
      closing("Unknown", 1, { funding_level: "unknown" }),
      closing("Partial", 2, { funding_level: "partial" }),
      closing("Amount", 3, { funding_level: "amount" }),
      closing("Tuition", 4, { funding_level: "tuition_full" }),
      closing("Full Living No Date", null, { funding_level: "full_living" }),
      closing("Full Living", 60, { funding_level: "full_living" }),
      closing("Living", 50, { funding_level: "living" }),
    ),
  });
  await openApp("/scholarships");
  await screen.findByRole("link", { name: "Living" });
  await userEvent.click(screen.getByRole("button", { name: "補助額度" }));

  expect(cardNames()).toEqual(["Living", "Full Living", "Full Living No Date", "Tuition", "Amount", "Partial", "Unknown"]);
  expect(currentUrl()).toBe("/scholarships?sort=funding");
});

test("最新收錄：新到舊，同一個台灣日期依截止日，沒有收錄時間的最後", async () => {
  fakeBackend({
    "/api/auth/me": visitor,
    "/api/scholarships": listOf(
      closing("No Listed Time", 1, { listed_at: null }),
      closing("Old", 2, { listed_at: "2026-11-08T02:00:00Z" }),
      // 這兩筆的 UTC 日期不同，台灣都是 12 月 25 日，所以比截止日，不比時刻
      closing("Same Day Later Deadline", 40, { listed_at: "2026-12-25T10:00:00Z" }),
      closing("Same Day Sooner Deadline", 10, { listed_at: "2026-12-24T17:00:00Z" }),
      closing("Newest", 90, { listed_at: "2026-12-25T16:30:00Z" }), // 台灣已經是 12 月 26 日
    ),
  });
  await openApp("/scholarships");
  await screen.findByRole("link", { name: "Newest" });
  await userEvent.click(screen.getByRole("button", { name: "最新收錄" }));

  expect(cardNames()).toEqual(["Newest", "Same Day Sooner Deadline", "Same Day Later Deadline", "Old", "No Listed Time"]);
  expect(currentUrl()).toBe("/scholarships?sort=newest");
});

test("有搜尋字時多「相關程度」而且是預設，也可以改用別的排序；清掉搜尋字後回到原本的預設", async () => {
  fakeBackend({ "/api/auth/me": visitor, "/api/scholarships": listOf(closing("Best Match", 60), closing("Soon", 5)) });
  await openApp("/scholarships?q=grant");
  await screen.findByRole("link", { name: "Soon" });
  expect(chosenSort()).toBe("相關程度");
  expect(cardNames()).toEqual(["Best Match", "Soon"]); // 後端給的順序

  await userEvent.click(screen.getByRole("button", { name: "即將截止" }));
  expect(cardNames()).toEqual(["Soon", "Best Match"]);
  expect(currentUrl()).toBe("/scholarships?q=grant&sort=deadline");
  await userEvent.click(screen.getByRole("button", { name: "相關程度" }));
  expect(currentUrl()).toBe("/scholarships?q=grant");

  await userEvent.click(screen.getByRole("button", { name: "清除" }));
  await waitFor(() => expect(currentUrl()).toBe("/scholarships"));
  await screen.findByRole("link", { name: "Soon" });
  expect(screen.queryByRole("button", { name: "相關程度" })).toBeNull();
  expect(chosenSort()).toBe("即將截止");
  expect(cardNames()).toEqual(["Soon", "Best Match"]);
});

test("網址的 sort：舊的 deadline 能用，看不懂或目前不能用的當成預設", async () => {
  const first = closing("Fits", 60, { group: "pass", score: 90 });
  const second = closing("Weak", 5, { group: "pass", score: 60 });
  fakeBackend({ "/api/auth/me": owner, "/api/scholarships": listOf(first, second) });
  await openApp("/scholarships?sort=deadline");
  await screen.findByRole("link", { name: "Weak" });
  expect(cardNames()).toEqual(["Weak", "Fits"]);

  // 沒搜尋時沒有「相關程度」；管理員的預設是依適合度，照適合度的分組顯示
  for (const sort of ["relevance", "toString"]) {
    cleanup();
    await openApp(`/scholarships?sort=${sort}`);
    await screen.findByRole("link", { name: "Fits" });
    expect(chosenSort()).toBe("依適合度");
    expect(cardNames()).toEqual(["Fits", "Weak"]);
    expect(screen.getByRole("heading", { level: 2, name: /還能申請/ })).toBeTruthy();
  }
});

test("「全額含生活費」只留學費全免又有生活費的，不含只有生活費的", async () => {
  fakeBackend({
    "/api/auth/me": visitor,
    "/api/scholarships": listOf(closing("Full", 5, { funding_level: "full_living" }), closing("Living Only", 6, { funding_level: "living" }), closing("Tuition Only", 7, { funding_level: "tuition_full" })),
  });
  await openApp("/scholarships");
  await screen.findByRole("link", { name: "Living Only" });
  await pick("補助", "全額含生活費");

  expect(cardNames()).toEqual(["Full"]);
  expect(currentUrl()).toBe("/scholarships?full=1");
});

test("「30 天內截止」：今天與第 30 天算，第 31 天、已截止、沒有截止日的不算", async () => {
  fakeBackend({
    "/api/auth/me": visitor,
    "/api/scholarships": listOf(closing("Ended", -1), closing("Today", 0), closing("Day 30", 30), closing("Day 31", 31), closing("No Date", null)),
  });
  await openApp("/scholarships");
  await screen.findByRole("link", { name: "Day 31" });
  await userEvent.click(screen.getByRole("button", { name: "30 天內截止" }));

  expect(cardNames()).toEqual(["Today", "Day 30"]);
  expect(currentUrl()).toBe("/scholarships?soon=1");
});

test("地點選單由資料產生：英國只列一次，沒有英國的資料就不出現；地區和國家一次選一個", async () => {
  const uk = { code: "GB", name: "英國" };
  const france = { code: "FR", name: "法國" };
  fakeBackend({ "/api/auth/me": visitor, "/api/scholarships": listOf(closing("Paris Grant", 5, { countries: [france] })) });
  await openApp("/scholarships");
  await screen.findByRole("link", { name: "Paris Grant" });
  expect(await optionsOf("地點")).toEqual(["所有地點", "歐洲其他國家（全部）", "法國"]);

  cleanup();
  const calls = fakeBackend({
    "/api/auth/me": visitor,
    "/api/scholarships": listOf(closing("Paris Grant", 5, { countries: [france] }), closing("London Grant", 6, { countries: [uk] }), closing("Nowhere Grant", 7, { countries: [] })),
  });
  await openApp("/scholarships");
  await screen.findByRole("link", { name: "London Grant" });
  expect(await optionsOf("地點")).toEqual(["所有地點", "英國", "歐洲其他國家（全部）", "法國"]);
  await pick("地點", "歐洲其他國家（全部）");
  expect(cardNames()).toEqual(["Paris Grant"]);
  expect(currentUrl()).toBe("/scholarships?region=europe");
  // 英國就是國家篩選，由後端篩
  await pick("地點", "英國");
  expect(currentUrl()).toBe("/scholarships?country=GB");
  expect(menu("地點").textContent).toBe("地點：英國");
  await waitFor(() => expect(calls).toContain("/api/scholarships?country=GB&open_only=true"));
  await pick("地點", "所有地點");
  expect(currentUrl()).toBe("/scholarships");
});

test("快速篩選、學位、搜尋取交集，「共 N 筆」是篩過的數字；條件都從網址讀回來，清除後全部拿掉", async () => {
  const spain = { countries: [{ code: "ES", name: "西班牙" }] };
  const uk = { countries: [{ code: "GB", name: "英國" }] };
  const calls = fakeBackend({
    "/api/auth/me": visitor,
    "/api/scholarships": listOf(
      closing("Late Match", 20, { ...spain, funding_level: "full_living", listed_at: "2026-11-08T02:00:00Z" }),
      closing("New Match", 25, { ...spain, funding_level: "full_living", listed_at: "2026-12-25T02:00:00Z" }),
      closing("Not Full", 5, spain),
      closing("Not Soon", 60, { ...spain, funding_level: "full_living" }),
      closing("Not Region", 5, { ...uk, funding_level: "full_living" }),
    ),
  });
  // 帶著網址打開＝重新整理
  await openApp("/scholarships?q=grant&degree=master&full=1&soon=1&region=europe&sort=newest");

  await screen.findByRole("link", { name: "New Match" });
  expect(cardNames()).toEqual(["New Match", "Late Match"]);
  expect(screen.getByText(/共 2 筆/)).toBeTruthy();
  expect(calls).toContain("/api/scholarships?q=grant&degree=master&open_only=true"); // 搜尋與學位由後端篩
  for (const name of ["30 天內截止", "最新收錄"]) {
    expect((await screen.findByRole("button", { name })).getAttribute("aria-pressed")).toBe("true");
  }

  expect(["地點", "學位", "補助"].map((name) => menu(name).textContent)).toEqual(["地點：歐洲其他國家（全部）", "學位：碩士", "補助：全額含生活費"]);

  await userEvent.click(screen.getByRole("button", { name: /清除.*篩選/ }));
  await waitFor(() => expect(currentUrl()).toBe("/scholarships"));
  await waitFor(() => expect(cardNames()).toHaveLength(5));
});

test("沒有符合的獎學金時有說明", async () => {
  fakeBackend({ "/api/auth/me": visitor, "/api/scholarships": listOf() });
  await openApp("/scholarships?degree=phd");

  expect(await screen.findByRole("heading", { level: 2 })).toBeTruthy();
  expect(screen.getByRole("button", { name: /清除.*篩選/ })).toBeTruthy();
});

test("後端有資料、只是被快速篩選篩到 0 筆時，一樣有說明、清除按鈕與例子；清除後資料回來", async () => {
  fakeBackend({ "/api/auth/me": visitor, "/api/scholarships": listOf(closing("Partial Grant", 5, { funding_level: "partial" })) });
  await openApp("/scholarships?full=1");

  expect(await screen.findByRole("heading", { level: 2 })).toBeTruthy();
  expect(screen.queryAllByRole("article")).toEqual([]);
  expect(screen.getByRole("link", { name: "德國" })).toBeTruthy(); // 可以直接點的例子
  await userEvent.click(screen.getByRole("button", { name: /清除.*篩選/ }));

  expect(await screen.findByRole("link", { name: "Partial Grant" })).toBeTruthy();
  expect(currentUrl()).toBe("/scholarships");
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

test("卡片用白話寫出獎學金可以用在哪裡；還不確定或沒判斷的不顯示", async () => {
  fakeBackend({
    "/api/auth/me": visitor,
    "/api/scholarships": listOf(
      sampleRow({ id: 1, name: "Portable Grant", tie: "portable", tie_owner: "UK Government" }),
      sampleRow({ id: 2, name: "School Grant", tie: "school", tie_owner: "University of Bath" }),
      sampleRow({ id: 3, name: "Programme Grant", tie: "programme", tie_owner: "Global MINDS" }),
      sampleRow({ id: 4, name: "Unclear Grant", tie: "unclear", tie_owner: null }),
      sampleRow({ id: 5, name: "Unjudged Grant", tie: null, tie_owner: null }),
    ),
  });
  await openApp("/scholarships");

  await screen.findByRole("link", { name: "Portable Grant" });
  const labels = screen.getAllByRole("article").map((card) => card.textContent?.match(/(可帶去多所學校|只限這所學校|只限這個學程)・(UK Government|University of Bath|Global MINDS)/)?.[0] ?? null);
  expect(labels).toEqual(["可帶去多所學校・UK Government", "只限這所學校・University of Bath", "只限這個學程・Global MINDS", null, null]);
  expect(document.body.textContent).not.toContain("unclear");
});

test("篩選可以用在哪裡：一次選一種、記在網址，選「不限」取消", async () => {
  const calls = fakeBackend({ "/api/auth/me": visitor, "/api/scholarships": listOf(sampleRow({ name: "Alpha Grant" })) });
  await openApp("/scholarships?open=0&tie=portable");

  // 網址帶著條件打開（重新整理、分享連結），選單寫出選了什麼，也照條件查詢
  await screen.findByRole("link", { name: "Alpha Grant" });
  expect(menu("適用範圍").textContent).toBe("適用範圍：可帶去多所學校");
  await waitFor(() => expect(calls).toContain("/api/scholarships?tie=portable"));

  await pick("適用範圍", "只限學校");
  expect(menu("適用範圍").textContent).toBe("適用範圍：只限學校");
  expect(currentUrl()).toBe("/scholarships?open=0&tie=school");
  await waitFor(() => expect(calls).toContain("/api/scholarships?tie=school"));

  await pick("適用範圍", "只限學程");
  await waitFor(() => expect(calls).toContain("/api/scholarships?tie=programme"));
  await pick("適用範圍", "不限");
  expect(currentUrl()).toBe("/scholarships?open=0");
});
  const school = screen.getByRole("button", { name: "只限學校" });
  expect(portable.getAttribute("aria-pressed")).toBe("true");
  await waitFor(() => expect(calls).toContain("/api/scholarships?tie=portable"));

  await userEvent.click(school);
  expect(portable.getAttribute("aria-pressed")).toBe("false");
  expect(school.getAttribute("aria-pressed")).toBe("true");
  expect(currentUrl()).toBe("/scholarships?open=0&tie=school");
  await waitFor(() => expect(calls).toContain("/api/scholarships?tie=school"));

  await userEvent.click(screen.getByRole("button", { name: "只限學程" }));
  await waitFor(() => expect(calls).toContain("/api/scholarships?tie=programme"));
  await userEvent.click(screen.getByRole("button", { name: "只限學程" }));
  expect(currentUrl()).toBe("/scholarships?open=0");
});
