// 暫時的檔案：故意失敗，用來確認「測試沒過時不會審查」（issue #58）。下一個 commit 會刪掉。
import { expect, test } from "vitest";

test("故意失敗", () => {
  expect(1).toBe(2);
});
