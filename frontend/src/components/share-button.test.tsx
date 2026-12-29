import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { ShareButton } from "@/components/share-button";

const cardClicked = vi.fn();

// 剪貼簿與 execCommand 是瀏覽器的功能，jsdom 沒有，這裡換成假的
function fakeClipboard(writeText: ((text: string) => Promise<void>) | undefined) {
  Object.defineProperty(navigator, "clipboard", { configurable: true, value: writeText && { writeText } });
}
async function pressCopy() {
  render(
    // 卡片整張可點：外面這層代表卡片
    <div onClick={cardClicked}>
      <ShareButton id={7} name="Eiffel Excellence" />
    </div>,
  );
  fireEvent.click(screen.getByRole("button", { name: /分享.*Eiffel Excellence/ }));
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
  Reflect.deleteProperty(navigator, "share");
  Reflect.deleteProperty(document, "execCommand");
});

test("按下後複製這一筆的完整網址，不觸發卡片換頁；提示出現後會消失", async () => {
  const copied: string[] = [];
  fakeClipboard(async (text) => void copied.push(text));
  await pressCopy();

  // 按下前後，按鈕上都有看得見的字，不是只有圖示
  expect(screen.getByRole("button").textContent).toBe("已複製");
  expect(copied).toEqual([`${window.location.origin}/scholarships/7`]);
  expect(cardClicked).not.toHaveBeenCalled();
  expect(message()).toBe("已複製連結");
  act(() => vi.advanceTimersByTime(2000));
  expect(message()).toBe("");
  expect(screen.getByRole("button").textContent).toBe("分享");
});

test("剪貼簿功能不能用（沒有，或被瀏覽器拒絕）時，改用舊方法複製同一個網址", async () => {
  for (const clipboard of [undefined, () => Promise.reject(new Error("NotAllowed"))]) {
    fakeClipboard(clipboard);
    // 舊方法是複製「目前選取的文字」，所以記下按下當時選到什麼
    const selected: string[] = [];
    Object.defineProperty(document, "execCommand", {
      configurable: true,
      value: () => {
        const field = document.activeElement as HTMLTextAreaElement;
        selected.push(field.value.slice(field.selectionStart, field.selectionEnd));
        return true;
      },
    });
    await pressCopy();

    expect(selected).toEqual([`${window.location.origin}/scholarships/7`]);
    expect(message()).toBe("已複製連結");
    expect(document.querySelector("textarea")).toBeNull(); // 用完要拿掉
    expect(document.activeElement).toBe(screen.getByRole("button")); // 鍵盤焦點回到按鈕
    cleanup();
  }
});

test("兩種方法都失敗時提示複製失敗，不會說已複製", async () => {
  fakeClipboard(undefined);
  for (const execCommand of [() => false, () => { throw new Error("blocked"); }]) {
    Object.defineProperty(document, "execCommand", { configurable: true, value: execCommand });
    await pressCopy();

    expect(message()).toContain("複製失敗");
    expect(document.querySelector("textarea")).toBeNull();
    cleanup();
  }
});

// 系統的分享選單也是瀏覽器的功能；回傳「分享了什麼」與「複製了什麼」
async function pressWithShareMenu(result: () => Promise<void>) {
  const shared: ShareData[] = [];
  const copied: string[] = [];
  Object.defineProperty(navigator, "share", { configurable: true, value: (data: ShareData) => (shared.push(data), result()) });
  fakeClipboard(async (text) => void copied.push(text));
  await pressCopy();
  return { shared, copied };
}

test("瀏覽器有分享選單時打開它，帶名稱與網址，不另外複製；使用者自己關掉選單時不出現提示", async () => {
  for (const result of [() => Promise.resolve(), () => Promise.reject(new DOMException("closed", "AbortError"))]) {
    const { shared, copied } = await pressWithShareMenu(result);
    expect(shared).toEqual([{ title: "Eiffel Excellence", url: `${window.location.origin}/scholarships/7` }]);
    expect(copied).toEqual([]);
    expect(message()).toBe("");
    expect(cardClicked).not.toHaveBeenCalled();
    cleanup();
  }
});

test("分享選單打不開（被瀏覽器拒絕）時改成複製網址", async () => {
  const { copied } = await pressWithShareMenu(() => Promise.reject(new DOMException("denied", "NotAllowedError")));
  expect(copied).toEqual([`${window.location.origin}/scholarships/7`]);
  expect(message()).toBe("已複製連結");
});
