import { expect, test } from "vitest";

import { fundingText } from "@/lib/funding";

// 一筆獎學金的補助程度與後端給的大概金額 → 畫面上的大字與標籤（docs/rebrand-plan.md 段 C 的表）
type Level = Parameters<typeof fundingText>[0]["funding_level"];
const show = (funding_level: Level, amount_headline: string | null) => {
  const { main, tag } = fundingText({ funding_level, amount_headline });
  return tag ? `${main}＋${tag}` : main;
};

test("有金額數字：大字是金額；全額與學費全免另加標籤", () => {
  expect(show("full_living", "每月 1,400 EUR")).toBe("每月 1,400 EUR＋全額含生活費");
  expect(show("living", "每月 992 EUR")).toBe("每月 992 EUR");
  expect(show("tuition_full", "一次 500 EUR")).toBe("一次 500 EUR＋學費全免");
  expect(show("amount", "第一年 500 GBP")).toBe("第一年 500 GBP");
  expect(show("partial", "每年 2,000–5,000 EUR")).toBe("每年 2,000–5,000 EUR");
  expect(show("unknown", "每年 5,000 EUR")).toBe("每年 5,000 EUR"); // 只有給歐盟的金額（issue #170）
});

test("沒有金額數字：一定有字，而且「100%」不和「全免」重複寫", () => {
  expect(show("full_living", null)).toBe("全額含生活費");
  expect(show("living", null)).toBe("有生活津貼，金額請看官網");
  expect(show("tuition_full", "學費減免 100%")).toBe("學費全免");
  expect(show("unknown", null)).toBe("金額請看官網");
});

test("部分減免保留百分比與「第一年」；人工標成部分減免、沒有任何數字時請人看官網", () => {
  expect(show("partial", "學費減免 50%")).toBe("部分學費減免（50%）");
  expect(show("partial", "第一年學費減免 50%")).toBe("部分學費減免（第一年 50%）");
  expect(show("partial", "學費減免 50–100%")).toBe("部分學費減免（50–100%）");
  expect(show("partial", null)).toBe("部分學費減免，金額請看官網");
});
