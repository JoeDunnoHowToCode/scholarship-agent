import { useSyncExternalStore } from "react";

// 手機版面的斷點：寬度不到 640px（全站只用這一個斷點，等於 Tailwind 的 sm）
const PHONE = "(max-width: 639px)";

// 視窗現在是不是手機寬度；視窗變寬或變窄時會自動更新。
// 用在「手機與桌機要畫出不同東西」的地方（例如導覽放頂端還是底部）；只是樣式不同的話用 Tailwind 的 sm: 就好。
export function useIsPhone() {
  return useSyncExternalStore(
    (onChange) => {
      const media = window.matchMedia?.(PHONE);
      media?.addEventListener("change", onChange);
      return () => media?.removeEventListener("change", onChange);
    },
    // 測試用的假頁面沒有 matchMedia，當成桌機
    () => window.matchMedia?.(PHONE).matches ?? false,
  );
}
