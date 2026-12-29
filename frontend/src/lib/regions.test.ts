import { expect, test } from "vitest";

import { regionsOf } from "@/lib/regions";

const countries = (...codes: string[]) => codes.map((code) => ({ code, name: code }));

test("只有英國的不算歐洲其他國家；同時有英國和其他歐洲國家的算", () => {
  expect(regionsOf(countries("GB"))).toEqual([]);
  expect(regionsOf(countries("DE"))).toEqual(["europe"]);
  expect(regionsOf(countries("FR", "GB"))).toEqual(["europe"]);
});

test("有其他洲夥伴國的歐洲學程只算歐洲；沒寫國家的不屬於任何地區", () => {
  expect(regionsOf(countries("ES", "BR", "JP"))).toEqual(["europe"]);
  expect(regionsOf([])).toEqual([]);
});
