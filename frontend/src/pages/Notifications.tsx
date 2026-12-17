import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate, useSearchParams } from "react-router";

import { api, unwrap, type Schemas } from "@/api/client";
import { Chip } from "@/components/chip";
import { PageSkeleton } from "@/components/page-skeleton";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { EVENT_KIND_NAMES, EVENT_STATUS_NAMES, nameOf, shortUrl, taipeiTime } from "@/lib/labels";
import { cn } from "@/lib/utils";

type Event = Schemas["EventOut"];

// 每日檢查報告這類系統通知和獎學金通知分開看（docs/ui-review-2.md D1）；選到的記在網址 ?kind=
const KINDS = [
  { value: "all", label: "全部" },
  { value: "scholarship", label: "獎學金" },
  { value: "system", label: "系統" },
];

// taipeiTime 是「2026/12/16 08:12」，拆成日期與時間。中間的空白有時不是一般的空格（依瀏覽器版本），所以用 \s 切
const dayOf = (iso: string) => taipeiTime(iso).split(/\s+/)[0];
const clockOf = (iso: string) => taipeiTime(iso).split(/\s+/)[1];

function dayName(day: string) {
  const now = Date.now();
  if (day === dayOf(new Date(now).toISOString())) return "今天";
  if (day === dayOf(new Date(now - 86_400_000).toISOString())) return "昨天";
  return day;
}

// 依台灣日期分組；後端已經由新到舊排好，分組後順序不變
function byDay(events: Event[]) {
  const days = new Map<string, Event[]>();
  for (const event of events) {
    const day = dayOf(event.created_at);
    days.set(day, [...(days.get(day) ?? []), event]);
  }
  return [...days];
}

function Item({ event }: { event: Event }) {
  const navigate = useNavigate();
  return (
    // 和獎學金有關的通知整則可點（ADR-092）；鍵盤與螢幕閱讀器用標題連結
    <li
      onClick={
        event.scholarship_id
          ? () => {
              if (window.getSelection()?.toString()) return; // 正在選取文字時不換頁
              navigate(`/scholarships/${event.scholarship_id}`);
            }
          : undefined
      }
      className={cn("space-y-1 py-4", event.scholarship_id && "group cursor-pointer")}
    >
      <div className="flex items-start justify-between gap-4">
        {event.scholarship_id ? (
          <Link
            to={`/scholarships/${event.scholarship_id}`}
            onClick={(click) => click.stopPropagation()}
            className="inline-flex min-h-11 min-w-0 items-center text-lg font-bold wrap-anywhere group-hover:text-highlight hover:underline"
          >
            {event.title}
          </Link>
        ) : (
          <p className="flex min-h-11 min-w-0 items-center text-lg font-bold wrap-anywhere">{event.title}</p>
        )}
        <span className="flex min-h-11 shrink-0 items-center font-mono text-sm text-muted-foreground">{clockOf(event.created_at)}</span>
      </div>
      {event.lines.map((line, index) => (
        <p key={index} className="wrap-anywhere">
          {line}
        </p>
      ))}
      {event.url && (
        <a
          href={event.url}
          target="_blank"
          rel="noreferrer"
          onClick={(click) => click.stopPropagation()}
          className="inline-flex min-h-11 items-center text-sm text-brand-text wrap-anywhere hover:underline"
        >
          {shortUrl(event.url)}
        </a>
      )}
      <p className="flex flex-wrap items-center gap-2 pt-1 text-sm text-muted-foreground">
        {nameOf(EVENT_KIND_NAMES, event.kind)}
        <Badge variant={event.status === "sent" ? "secondary" : event.status === "failed" ? "destructive" : "outline"}>
          {nameOf(EVENT_STATUS_NAMES, event.status)}
        </Badge>
      </p>
    </li>
  );
}

export default function Notifications() {
  const [params, setParams] = useSearchParams();
  const kind = KINDS.find((k) => k.value === params.get("kind"))?.value ?? "all";
  const events = useQuery({
    queryKey: ["events"],
    queryFn: async () => unwrap(await api.GET("/api/events", { params: { query: { limit: 50 } } })),
  });
  if (events.isPending) return <PageSkeleton />;
  if (events.isError)
    return (
      <Alert variant="destructive">
        <AlertTitle>讀不到通知</AlertTitle>
        <AlertDescription>{events.error.message}</AlertDescription>
      </Alert>
    );
  const shown = events.data.filter((e) => kind === "all" || (kind === "system") === (e.kind === "system"));
  return (
    <div className="space-y-6">
      <header className="space-y-2">
        <h1 className="font-heading text-[clamp(30px,5vw,44px)] leading-tight font-black">通知</h1>
        {/* 第一次啟用時記下、沒有送出的基準線不列（ADR-062） */}
        <p className="text-sm text-muted-foreground">最近 50 則，新的在上面。</p>
      </header>
      <div className="flex flex-wrap gap-2" role="group" aria-label="篩選">
        {KINDS.map((k) => (
          <Chip key={k.value} pressed={kind === k.value} onClick={() => setParams(k.value === "all" ? {} : { kind: k.value }, { replace: true })}>
            {k.label}
          </Chip>
        ))}
      </div>
      {shown.length === 0 && (
        <p className="rounded-2xl bg-card p-6 text-muted-foreground">
          {events.data.length === 0 ? "還沒有通知。找到新的獎學金、日期有變或快截止時，會列在這裡。" : "最近 50 則裡沒有這一類的通知。"}
        </p>
      )}
      {byDay(shown).map(([day, items]) => (
        <section key={day} aria-labelledby={`day-${day}`} className="rounded-2xl bg-card px-6 pt-6 pb-2">
          <h2 id={`day-${day}`} className="font-heading text-[22px] leading-snug font-black">
            {dayName(day)}
          </h2>
          <ul className="divide-y">
            {items.map((event) => (
              <Item key={event.id} event={event} />
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}
