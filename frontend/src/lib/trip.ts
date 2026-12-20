// 獎學金卡片與詳細頁共用的兩件事：要去哪裡、什麼時候截止
import type { Schemas } from "@/api/client";

// 去哪裡：一個國家寫國名，不只一個寫「歐洲多國」
export function destination(countries: Schemas["Country"][]): string {
  if (countries.length === 0) return "國家沒寫";
  return countries.length === 1 ? countries[0].name : "歐洲多國";
}

// 某個時刻在台灣是哪一天，格式 2026-12-16
export const taipeiDate = (time: Date) => new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Taipei" }).format(time);
// 兩個「年-月-日」差幾天
export const daysBetween = (from: string, to: string) => Math.round((Date.parse(`${to}T00:00:00Z`) - Date.parse(`${from}T00:00:00Z`)) / 86_400_000);

export type Deadline = { label: string; date: string; left: string | null; notes: string[] };

// 後端給的申請日期是一行字，例如「2026-10-01 → 2027-01-08（開放中，截止日要再看官網確認）」
// （backend 的 describe_cycle）。這裡拆成畫面要的樣子：
//   { label: "申請截止", date: "2027-01-08", left: "剩 23 天", notes: ["截止日要再看官網確認"] }
// 沒有日期、或格式對不上時回傳 null，由畫面改顯示原本那行字或原因。
// 截止日用這一行的，不用 next_deadline：這一行已經照官網的時區算好日期，next_deadline 換成台灣時間可能差一天。
export function parseDeadline(line: string | null): Deadline | null {
  const found = line?.match(/^(.+) → (\d{4}-\d{2}-\d{2})（(.+)）$/);
  if (!found) return null;
  const [, opens, date, inside] = found;
  const [status, ...notes] = inside.split("，");
  const days = daysBetween(taipeiDate(new Date()), date);
  const canApply = (status === "開放中" || status === "即將開放") && days >= 0;
  return {
    label: status === "預估" ? "預估截止" : "申請截止",
    date,
    left: canApply ? (days === 0 ? "今天截止" : `剩 ${days} 天`) : null,
    notes: [...(!canApply && status !== "預估" ? ["已截止"] : []), ...(status === "即將開放" ? [`${opens} 開放申請`] : []), ...notes],
  };
}
