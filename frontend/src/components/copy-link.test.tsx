import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { CopyLink } from "@/components/copy-link";

const cardClicked = vi.fn();

// 剪貼簿與 execCommand 是瀏覽器的功能，jsdom 沒有，這裡換成假的
function fakeClipboard(writeText: ((text: string) => Promise<void>) | undefined) {
  Object.defineProperty(navigator, "clipboard", { configurable: true, value: writeText && { writeText } });
}
async function pressCopy() {
  render(
    // 卡片整張可點：外面這層代表卡片
    <div onClick={cardClicked}>
      <CopyLink id={7} name="Eiffel Excellence" />
    </div>,
  );
  fireEvent.click(screen.getByRole("button", { name: /複製.*Eiffel Excellence/ }));
  await act(async () => {}); // 等剪貼簿回應
}
const message = () => screen.getByRole("status").textContent;

beforeEach(() => {
  vi.useFakeTimers();
  cardClicked.mockClear();
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  Reflect.deleteProperty(navigator, "clipboard");
  Reflect.deleteProperty(document, "execCommand");
});

test("按下後複製這一筆的完整網址，不觸發卡片換頁；提示出現後會消失", async () => {
  const copied: string[] = [];
  fakeClipboard(async (text) => void copied.push(text));
  await pressCopy();

  expect(copied).toEqual([`${window.location.origin}/scholarships/7`]);
  expect(cardClicked).not.toHaveBeenCalled();
  expect(message()).toBe("已複製");
  act(() => vi.advanceTimersByTime(2000));
  expect(message()).toBe("");
});
