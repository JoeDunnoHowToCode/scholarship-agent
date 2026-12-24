import { expect, test } from "vitest";

import { issueName, verificationNote } from "./labels";

test("類別名稱太長的問題用中文說明，不直接顯示內部代號", () => {
  expect(issueName("name_too_long")).toBe("類別名稱太長，可能把資格說明當成了名稱，請看原文");
});

test("核對沒過依原因寫不同的話，讓訪客知道是哪一種（issue #149）", () => {
  expect(verificationNote("no_evidence")).toBe("這一項沒有附上官網原文，請到官網確認");
  expect(verificationNote("quote_not_found")).toBe("附上的原文和官網寫法不同，請到官網確認");
  expect(verificationNote("not_supported")).toBe("附上的原文不足以確認這一項，請看下面的原文");
  expect(verificationNote("year_not_in_quote")).toBe("原文沒寫年份，請到官網確認");
  expect(verificationNote("supported")).toBeNull();
});

test("截止日核對過、只有開放日年份是推算的，不顯示警告（issue #170）", () => {
  expect(verificationNote("opens_year_inferred")).toBeNull();
});
