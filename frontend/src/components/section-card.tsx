import type { ReactNode } from "react";

// 區塊卡片（MASTER.md 第 5 節）：標題加內容。id 是跳轉用的錨點；tabIndex -1 讓程式可以把鍵盤焦點移到這一區
export function SectionCard({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return (
    <section id={id} tabIndex={-1} aria-labelledby={`${id}-title`} className="scroll-mt-4 space-y-4 rounded-2xl bg-card p-6 outline-none">
      <h2 id={`${id}-title`} className="font-heading text-[22px] leading-snug font-black">
        {title}
      </h2>
      {children}
    </section>
  );
}
