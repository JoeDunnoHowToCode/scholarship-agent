import { Bell } from "lucide-react";
import { Link, useNavigate } from "react-router";

import type { Schemas } from "@/api/client";
import { Badge } from "@/components/ui/badge";
import { CHECK_NAMES, DEGREE_LABELS, nameOf } from "@/lib/labels";

type Row = Schemas["ScholarshipRow"];

// 去哪裡：一個國家寫國名，不只一個寫「歐洲多國」
function destination(row: Row): string {
  if (row.countries.length === 0) return "國家沒寫";
  return row.countries.length === 1 ? row.countries[0].name : "歐洲多國";
}

// 今天的日期（台灣時間），格式 2026-12-16
const todayInTaipei = () => new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Taipei" }).format(new Date());
// 兩個「年-月-日」差幾天
const daysBetween = (from: string, to: string) => Math.round((Date.parse(`${to}T00:00:00Z`) - Date.parse(`${from}T00:00:00Z`)) / 86_400_000);

// 後端給的申請日期是一行字，例如「2026-10-01 → 2027-01-08（開放中，截止日要再看官網確認）」
// （backend 的 describe_cycle）。這裡拆成開放日、截止日、狀態與其他說明。
// 截止日用這一行的，不用 next_deadline：這一行已經照官網的時區算好日期，next_deadline 換成台灣時間可能差一天。
function parseDeadline(line: string | null) {
  const found = line?.match(/^(.+) → (\d{4}-\d{2}-\d{2})（(.+)）$/);
  if (!found) return null;
  const [status, ...notes] = found[3].split("，");
  return { opens: found[1], closes: found[2], status, notes };
}

function Stub({ row }: { row: Row }) {
  const deadline = parseDeadline(row.deadline_line);
  if (!deadline) {
    // 沒有申請期時寫原因（ADR-119），例如「不用另外申請：符合條件就自動給」
    return <p className="text-sm text-muted-foreground">{row.deadline_line ?? row.no_date_text ?? row.time_reason ?? "官網沒寫申請日期"}</p>;
  }
  const canApply = deadline.status === "開放中" || deadline.status === "即將開放";
  const left = daysBetween(todayInTaipei(), deadline.closes);
  return (
    <>
      <p className="text-xs text-muted-foreground">{deadline.status === "預估" ? "預估截止" : "申請截止"}</p>
      <p className="font-mono text-[17px] font-semibold tabular-nums">{deadline.closes}</p>
      {canApply && left >= 0 ? (
        <p className="text-sm font-bold text-highlight">{left === 0 ? "今天截止" : `剩 ${left} 天`}</p>
      ) : (
        deadline.status !== "預估" && <p className="text-sm text-muted-foreground">已截止</p>
      )}
      {deadline.status === "即將開放" && <p className="text-xs text-muted-foreground">{deadline.opens} 開放申請</p>}
      {deadline.notes.map((note) => (
        <p key={note} className="text-xs text-muted-foreground">
          {note}
        </p>
      ))}
    </>
  );
}

// 登機證卡片（MASTER.md 第 5 節）：左邊是去哪裡、名稱、學位與機構、金額；右邊（票根）是截止日與剩幾天。
// 管理員多看到適合度、待確認或不符合的項目、有沒有未讀的變更；groupLabel 是搜尋時標出的時間分組。
export function BoardingPass({ row, isAdmin, groupLabel }: { row: Row; isAdmin: boolean; groupLabel?: string }) {
  const navigate = useNavigate();
  const flags = [
    ...row.unclear.map((check) => `${nameOf(CHECK_NAMES, check)}待確認`),
    ...row.failed.map((check) => `${nameOf(CHECK_NAMES, check)}不符合`),
  ];
  const degrees = row.degrees.map((degree) => nameOf(DEGREE_LABELS, degree)).join("、");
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
        <p className="font-mono text-xs font-semibold tracking-[0.12em] text-brand-text">台灣 → {destination(row)}</p>
        <h3 className="line-clamp-2 font-heading text-xl leading-snug font-bold">
          <Link to={`/scholarships/${row.id}`} state={{ fromList: true }} onClick={(event) => event.stopPropagation()} className="outline-none">
            {row.name}
          </Link>
        </h3>
        <p className="text-sm text-muted-foreground">{[row.name_zh, [degrees, row.provider].filter(Boolean).join(" · ")].filter(Boolean).join("｜")}</p>
        {row.amount_headline && <p className="pt-1 text-[22px] leading-tight font-bold text-brand-text">{row.amount_headline}</p>}
        {(row.stale || row.status === "archived" || groupLabel || (isAdmin && flags.length > 0)) && (
          <div className="flex flex-wrap gap-2 pt-1">
            {groupLabel && <Badge variant="secondary">{groupLabel}</Badge>}
            {row.stale && <Badge variant="destructive">最近一次截止日在兩年前，官網可能沒更新</Badge>}
            {row.status === "archived" && <Badge variant="secondary">已封存</Badge>}
            {isAdmin &&
              flags.map((flag) => (
                <Badge key={flag} variant="outline">
                  {flag}
                </Badge>
              ))}
          </div>
        )}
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
      </div>
    </article>
  );
}
