import { expect, test } from "vitest";

import { issueName } from "./labels";

test("類別名稱太長的問題用中文說明，不直接顯示內部代號", () => {
  expect(issueName("name_too_long")).toBe("類別名稱太長，可能把資格說明當成了名稱，請看原文");
});
