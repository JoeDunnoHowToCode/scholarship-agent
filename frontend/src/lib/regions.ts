// 獎學金屬於哪個地區（issue #187），給列表頁的地區篩選用
import type { Schemas } from "@/api/client";

// 按鈕上的名稱；之後加其他洲就加在這裡，並在 regionsOf 加規則
export const REGION_NAMES = { europe: "歐洲", uk: "英國" } as const;
export type Region = keyof typeof REGION_NAMES;

// 英國以外的歐洲國家，和後端 discovery/candidates.py 的 EUROPE 一致（有測試比對）
export const EUROPE = new Set([
  ...["AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU", "IE", "IT", "LV", "LT"],
  ...["LU", "MT", "NL", "PL", "PT", "RO", "SK", "SI", "ES", "SE"], // 歐盟
  ...["IS", "LI", "NO", "CH"], // 歐洲經濟區、瑞士
  ...["AL", "AD", "BA", "ME", "MK", "RS", "MD", "UA", "MC", "SM", "VA", "XK", "TR"], // 其他歐洲國家
]);

// 例：[FR, GB] → ["europe", "uk"]；[ES, BR] → ["europe"]（歐洲學程的夥伴國不另外算別的洲）；[] → []
export function regionsOf(countries: Schemas["Country"][]): Region[] {
  const regions: Region[] = [];
  if (countries.some(({ code }) => EUROPE.has(code))) regions.push("europe");
  if (countries.some(({ code }) => code === "GB")) regions.push("uk");
  return regions;
}
