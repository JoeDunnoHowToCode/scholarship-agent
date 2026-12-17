// 設計規則的檢查（design-system/scholarship-agent/MASTER.md）：掃過每一頁與每個元件的原始碼。
// 這兩條規則用畫面測不出來（色碼寫死時畫面照樣正常），所以直接讀檔案。
import { expect, test } from "vitest";

// import.meta.glob 是 Vite 的功能：一次讀進符合路徑的所有檔案；?raw 表示拿檔案的文字，不執行它
const files = import.meta.glob<string>(["./pages/**/*.tsx", "./components/**/*.tsx", "!./**/*.test.tsx"], { query: "?raw", import: "default", eager: true });

// 拿掉註解：註解裡可以寫 ADR 編號，那是給看程式的人看的，不會出現在畫面上
const code = (text: string) => text.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|\s)\/\/.*$/gm, "$1");

// 回傳「檔名:行號 那一行」，測試失敗時一眼看得到是哪裡
function findLines(pattern: RegExp) {
  return Object.entries(files).flatMap(([name, text]) =>
    code(text)
      .split("\n")
      .flatMap((line, index) => (pattern.test(line) ? [`${name}:${index + 1} ${line.trim()}`] : [])),
  );
}

test("掃得到頁面與元件的檔案", () => {
  expect(Object.keys(files)).toContain("./pages/Home.tsx");
  expect(Object.keys(files)).toContain("./components/boarding-pass.tsx");
});

test("頁面與元件裡，註解以外的地方沒有 ADR 編號（訪客看不懂）", () => {
  expect(findLines(/ADR-?\s?\d+/)).toEqual([]);
});

test("頁面與元件裡沒有寫死的顏色，顏色一律用 index.css 的變數", () => {
  expect(findLines(/#[0-9A-Fa-f]{6}\b|\b(rgba?|hsla?|oklch|oklab)\(/)).toEqual([]);
});
