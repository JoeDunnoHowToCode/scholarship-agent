// 原文引用（MASTER.md 第 5 節）：上方小字寫是哪一項，下面是官網的原句
export function Quote({ label, text }: { label?: string; text: string }) {
  return (
    <blockquote className="max-w-prose space-y-1 rounded-r-xl border-l-[3px] border-brand-text bg-secondary px-4 py-3 text-sm">
      {label && <p className="text-xs font-bold text-brand-text">{label}</p>}
      <p className="leading-relaxed wrap-anywhere">「{text}」</p>
    </blockquote>
  );
}
