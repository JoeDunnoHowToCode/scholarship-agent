import type { Schemas } from "@/api/client";

type Item = Pick<Schemas["ScholarshipRow"], "funding_level" | "amount_headline">;

export function fundingText(_item: Item): { main: string; tag: string | null } {
  return { main: "", tag: null };
}
