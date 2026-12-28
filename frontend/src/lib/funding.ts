// 補助那一行要寫什麼（docs/rebrand-plan.md 段 C）：卡片與詳細頁共用，兩邊的字才會一樣
import type { Schemas } from "@/api/client";

type Item = Pick<Schemas["ScholarshipRow"], "funding_level" | "amount_headline">;

// main 是大字，一定有字；tag 是金額旁邊的標籤，沒有就是 null。例如：
//   full_living ＋「每月 1,400 EUR」→ { main: "每月 1,400 EUR", tag: "全額含生活費" }
//   full_living ＋ 沒有金額數字     → { main: "全額含生活費", tag: null }（同一件事不寫兩次）
export function fundingText({ funding_level: level, amount_headline: headline }: Item): { main: string; tag: string | null } {
  // 後端的大概金額有兩種：錢（每月 1,400 EUR）與百分比（學費減免 50%）；只有錢算「有金額數字」
  const money = headline && !headline.includes("%") ? headline : null;
  const label = level === "full_living" ? "全額含生活費" : level === "tuition_full" ? "學費全免" : null;
  if (money) return { main: money, tag: label };
  if (label) return { main: label, tag: null };
  if (level === "living") return { main: "有生活津貼，金額請看官網", tag: null };
  if (level === "partial") {
    // 「第一年學費減免 50%」→「第一年 50%」
    const cut = headline?.replace("學費減免", "").trim().replace(/^第一年\s*/, "第一年 ");
    return { main: cut ? `部分學費減免（${cut}）` : "部分學費減免，金額請看官網", tag: null };
  }
  return { main: headline ?? "金額請看官網", tag: null };
}
