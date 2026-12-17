import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

// 篩選鈕：膠囊形、高 44px；選中時是品牌色底，並用 aria-pressed 告訴螢幕閱讀器。
// expanded：這顆鈕是用來展開、收起一塊內容時才給（aria-expanded）
export function Chip({ pressed, expanded, onClick, className, children }: { pressed: boolean; expanded?: boolean; onClick: () => void; className?: string; children: ReactNode }) {
  return (
    <button
      type="button"
      aria-pressed={expanded === undefined ? pressed : undefined}
      aria-expanded={expanded}
      onClick={onClick}
      className={cn(
        "h-11 cursor-pointer rounded-full border px-4 text-sm whitespace-nowrap outline-none focus-visible:ring-2 focus-visible:ring-ring",
        // 深色模式的頁面底本身就是深綠，品牌色底看不出選中，所以改用淺綠底配深色字
        pressed
          ? "border-primary bg-primary font-bold text-primary-foreground dark:border-brand-text dark:bg-brand-text dark:text-background"
          : "border-border bg-card hover:border-brand-text",
        className,
      )}
    >
      {children}
    </button>
  );
}
