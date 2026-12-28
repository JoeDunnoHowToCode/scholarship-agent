// 獎學金屬於哪個地區（issue #187）
import type { Schemas } from "@/api/client";

export type Region = "europe" | "uk";
export const EUROPE = new Set<string>();
export function regionsOf(_countries: Schemas["Country"][]): Region[] {
  return [];
}
