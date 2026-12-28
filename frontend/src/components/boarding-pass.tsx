import { Bell } from "lucide-react";
import { Link, useNavigate } from "react-router";

import type { Schemas } from "@/api/client";
import { CopyLink } from "@/components/copy-link";
import { ScholarshipBadges } from "@/components/scholarship-badges";
import { Badge } from "@/components/ui/badge";
import { fundingText } from "@/lib/funding";
import { CHECK_NAMES, nameOf } from "@/lib/labels";
import { SITE_NAME } from "@/lib/site";
import { destination, parseDeadline } from "@/lib/trip";

type Row = Schemas["ScholarshipRow"];

function Stub({ row }: { row: Row }) {
  const deadline = parseDeadline(row.deadline_line);
  if (!deadline) {
    // 沒有申請期時寫原因（ADR-119），例如「不用另外申請：符合條件就自動給」
    return <p className="text-sm text-muted-foreground">{row.deadline_line ?? row.no_date_text ?? row.time_reason ?? "官網沒寫申請日期"}</p>;
  }
  return (
    <>
      <p className="text-xs text-muted-foreground">{deadline.label}</p>
      <p className="font-mono text-[17px] font-semibold tabular-nums">{deadline.date}</p>
      {deadline.left && <p className="text-sm font-bold text-highlight">{deadline.left}</p>}
      {deadline.notes.map((note) => (
        <p key={note} className="text-xs text-muted-foreground">
          {note}
        </p>
      ))}
    </>
  );
}

// 登機證卡片（MASTER.md 第 5 節）：左邊是去哪裡、名稱、機構、金額、膠囊標籤；右邊（票根）是截止日、剩幾天、複製連結與署名。
// 管理員多看到適合度、待確認或不符合的項目、有沒有未讀的變更；groupLabel 是搜尋時標出的時間分組。
export function BoardingPass({ row, isAdmin, groupLabel }: { row: Row; isAdmin: boolean; groupLabel?: string }) {
  const navigate = useNavigate();
  const funding = fundingText(row);
  const flags = [
    ...row.unclear.map((check) => `${nameOf(CHECK_NAMES, check)}待確認`),
    ...row.failed.map((check) => `${nameOf(CHECK_NAMES, check)}不符合`),
  ];
  return (
    // 整張卡片可點（UI 計畫 A2）：點任何地方都進詳細頁；鍵盤與螢幕閱讀器仍用標題連結，只停一次
    <article
      onClick={() => {
        if (window.getSelection()?.toString()) return; // 正在選取文字（例如複製名稱）時不換頁
        navigate(`/scholarships/${row.id}`, { state: { fromList: true } });
      }}
      className="flex cursor-pointer flex-col gap-4 rounded-2xl border border-transparent bg-card p-6 transition-colors hover:border-brand-text has-[a:focus-visible]:ring-2 has-[a:focus-visible]:ring-ring sm:flex-row sm:gap-6"
    >
      <div className="flex min-w-0 flex-1 flex-col gap-2">
        <p className="font-mono text-xs font-semibold tracking-[0.12em] text-brand-text">台灣 → {destination(row.countries)}</p>
        <h3 className="font-heading text-xl leading-snug font-bold wrap-anywhere">
          <Link to={`/scholarships/${row.id}`} state={{ fromList: true }} onClick={(event) => event.stopPropagation()} className="outline-none">
            {row.short_name ?? row.name}
          </Link>
        </h3>
        {row.provider && <p className="text-sm text-muted-foreground">{row.provider}</p>}
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2 pt-1">
          <p className="text-[22px] leading-tight font-bold text-brand-text">{funding.main}</p>
          {funding.tag && <Badge variant="secondary">{funding.tag}</Badge>}
        </div>
        {/* empty:hidden：一個標籤都沒有時，不留一條空白 */}
        <div className="flex flex-wrap gap-2 pt-1 empty:hidden">
          {groupLabel && <Badge variant="secondary">{groupLabel}</Badge>}
          <ScholarshipBadges item={row} />
          {isAdmin &&
            flags.map((flag) => (
              <Badge key={flag} variant="outline">
                {flag}
              </Badge>
            ))}
        </div>
        {isAdmin && row.category && row.category !== row.name && <p className="text-sm text-muted-foreground">分數來自類別：{row.category}</p>}
      </div>
      {/* 票根：手機在下方（上邊虛線），640px 以上在右側（左邊虛線） */}
      <div className="flex shrink-0 flex-col gap-1 border-t-2 border-dashed border-border pt-4 sm:w-44 sm:border-t-0 sm:border-l-2 sm:pt-0 sm:pl-6">
        {isAdmin && (
          <div className="flex flex-wrap items-center gap-2 pb-2">
            <span className="rounded-full bg-secondary px-3 py-1 text-xs font-bold text-brand-text">
              {row.score === null ? (
                "未評分"
              ) : (
                <>
                  適合度 <span className="font-mono tabular-nums">{Math.round(row.score)} 分</span>
                </>
              )}
            </span>
            {row.has_unseen_changes && (
              <span className="flex items-center gap-1 text-xs font-bold text-highlight">
                <Bell className="size-3.5" aria-hidden="true" />
                有變更
              </span>
            )}
          </div>
        )}
        <Stub row={row} />
        {/* 手機：複製鈕在左、署名在右；桌機票根窄，署名放在複製鈕下面。-ml-3.5 讓圖示對齊上面的字 */}
        <div className="mt-auto flex items-center justify-between gap-2 sm:flex-col sm:items-stretch sm:gap-0">
          <div className="-ml-3.5 min-w-0">
            <CopyLink id={row.id} name={row.short_name ?? row.name} />
          </div>
          <p data-slot="signature" className="shrink-0 text-right text-xs text-muted-foreground">
            {SITE_NAME}
          </p>
        </div>
      </div>
    </article>
  );
}
