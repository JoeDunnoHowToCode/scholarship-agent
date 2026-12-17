import { ChevronRight } from "lucide-react";
import type { ReactNode } from "react";

// 收起來的一塊：點標題才展開。用原生的 <details>：鍵盤和螢幕閱讀器都能用，
// Chrome 的 ⌘F 也會自動展開找到的段落
export function Fold({ title, children }: { title: ReactNode; children: ReactNode }) {
  return (
    <details className="group text-sm">
      <summary className="flex h-11 w-fit cursor-pointer list-none items-center gap-1 rounded-md font-bold outline-none hover:text-highlight focus-visible:ring-2 focus-visible:ring-ring [&::-webkit-details-marker]:hidden">
        {title}
        <ChevronRight className="size-4 transition-transform group-open:rotate-90" aria-hidden="true" />
      </summary>
      <div className="pt-2">{children}</div>
    </details>
  );
}
