import { readFileSync } from "node:fs";
import path from "node:path";

import { expect, test } from "vitest";

import { EUROPE, regionsOf } from "@/lib/regions";

const countries = (...codes: string[]) => codes.map((code) => ({ code, name: code }));

test("英國獨立；同時有英國和其他歐洲國家的，兩邊都算", () => {
  expect(regionsOf(countries("GB"))).toEqual(["uk"]);
  expect(regionsOf(countries("DE"))).toEqual(["europe"]);
  expect(regionsOf(countries("FR", "GB"))).toEqual(["europe", "uk"]);
});

test("有其他洲夥伴國的歐洲學程只算歐洲；沒寫國家的不屬於任何地區", () => {
  expect(regionsOf(countries("ES", "BR", "JP"))).toEqual(["europe"]);
  expect(regionsOf([])).toEqual([]);
});

test("歐洲的國碼和後端 candidates.py 的 EUROPE 一致（英國另外算）", () => {
  const source = readFileSync(path.resolve(import.meta.dirname, "../../../backend/app/features/discovery/candidates.py"), "utf8");
  const block = source.match(/^EUROPE = frozenset\(\{([\s\S]*?)^\}\)/m)?.[1] ?? "";
  const backend = [...block.matchAll(/"([A-Z]{2})"/g)].map((found) => found[1]);
  expect(backend).toContain("GB");
  expect([...EUROPE, "GB"].sort()).toEqual(backend.sort());
});
