import { useQuery } from "@tanstack/react-query";
import { useState, type FormEvent, type ReactNode } from "react";
import { useSearchParams } from "react-router";

import { api, unwrap, type Schemas } from "@/api/client";
import { BoardingPass } from "@/components/boarding-pass";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { useAuth } from "@/lib/auth";
import { DEGREE_NAMES } from "@/lib/labels";
import { cn } from "@/lib/utils";

type Row = Schemas["ScholarshipRow"];
type Degree = "bachelor" | "master" | "phd";

// 畫面上的分組（ADR-106）：後端的三組（ADR-059）裡，「時間待確認」再依有沒有申請日期拆成兩組，
// 有日期的排前面，不會被 90 多筆沒有日期的淹沒。只影響顯示，分數與通知不變
const SHOWN_GROUPS = {
  pass: "還能申請",
  unclear_dated: "時間待確認：有申請日期",
  unclear_none: "時間待確認：沒有可用的申請日期",
  fail: "已截止或不適用",
  none: "還沒評分",
} as const;
type ShownGroup = keyof typeof SHOWN_GROUPS;
const SHOWN_ORDER = Object.keys(SHOWN_GROUPS) as ShownGroup[];

function shownGroup(row: Row): ShownGroup {
  if (row.group === "unclear") return row.deadline_line ? "unclear_dated" : "unclear_none";
  return row.group === "pass" || row.group === "fail" ? row.group : "none";
}

// 下拉選單的「全部」：API 收到時當成沒有篩選
const ALL = "all";

type Filters = {
  q: string;
  country: string;
  degree: string;
  openOnly: boolean;
  after: string;
  before: string;
  archived: boolean;
  sort: string; // 管理員的排序：空字串是依適合度（預設），"deadline" 是依截止日
};


// 篩選條件存在網址參數（UI 計畫 A1）：按上一頁、重新整理、分享網址都保得住，例如 /scholarships?open=1&degree=master
const PARAM_NAMES: Record<keyof Filters, string> = {
  q: "q",
  country: "country",
  degree: "degree",
  openOnly: "open",
  after: "after",
  before: "before",
  archived: "archived",
  sort: "sort",
};

function filtersFrom(params: URLSearchParams): Filters {
  return {
    q: params.get("q") ?? "",
    country: params.get("country") ?? ALL,
    degree: params.get("degree") ?? ALL,
    openOnly: params.get("open") === "1",
    after: params.get("after") ?? "",
    before: params.get("before") ?? "",
    archived: params.get("archived") === "1",
    sort: params.get("sort") ?? "",
  };
}

// 預設值（空字串、「全部」、關閉）不寫進網址，網址保持乾淨
function paramsFrom(filters: Filters): URLSearchParams {
  const params = new URLSearchParams();
  for (const [key, name] of Object.entries(PARAM_NAMES) as [keyof Filters, string][]) {
    const value = filters[key];
    if (value === true) params.set(name, "1");
    else if (typeof value === "string" && value !== "" && value !== ALL) params.set(name, value);
  }
  return params;
}

export default function ScholarshipList() {
  const auth = useAuth();
  const isAdmin = auth.isAdmin;
  const [params, setParams] = useSearchParams();
  const filters = filtersFrom(params);
  // 手機上國家、學位、日期、已封存收進「更多篩選」（ADR-106）；桌機一直顯示
  const [moreOpen, setMoreOpen] = useState(false);
  // 搜尋框打字時先存在這裡，按 Enter 或「搜尋」才送出（管理員搜尋會算向量）
  const [draft, setDraft] = useState(filters.q);
  // 沒填的條件不送（undefined 不會出現在網址上）
  const query = {
    q: filters.q || undefined,
    country: filters.country === ALL ? undefined : filters.country,
    degree: filters.degree === ALL ? undefined : (filters.degree as Degree),
    open_only: filters.openOnly || undefined,
    deadline_after: filters.after || undefined,
    deadline_before: filters.before || undefined,
    archived: filters.archived || undefined, // 預設不列已封存的（ADR-106）
  };
  const list = useQuery({
    queryKey: ["scholarships", isAdmin, query],
    queryFn: async () => unwrap(await api.GET("/api/scholarships", { params: { query } })),
    enabled: !auth.isLoading,
    // 個人資料改過、評分還在背景更新時，每 5 秒重抓一次，直到更新完（僅管理員）
    refetchInterval: (current) => (isAdmin && current.state.data?.scores_outdated ? 5000 : false),
  });
  // 國家選單用全部獎學金的國家，不受目前的篩選影響（和沒有篩選的列表共用快取）
  const everything = useQuery({
    queryKey: ["scholarships", isAdmin, {}],
    queryFn: async () => unwrap(await api.GET("/api/scholarships")),
    enabled: !auth.isLoading,
  });
  const countryItems = [{ value: ALL, label: "所有國家" }, ...countriesOf(everything.data?.rows ?? [])];
  // replace：改篩選不多留一筆瀏覽紀錄，上一頁直接回到上一個頁面
  const update = (change: Partial<Filters>) => setParams(paramsFrom({ ...filters, ...change }), { replace: true });
  const search = (event: FormEvent) => {
    event.preventDefault();
    update({ q: draft.trim() });
  };
  const searching = filters.q !== "";
  const byDeadline = isAdmin && filters.sort === "deadline";
  // 僅管理員、未搜尋、依適合度時照分組排；公開檢視或搜尋時維持後端順序（sort 是穩定排序，同組裡維持後端的分數順序）
  const showGroups = isAdmin && !searching && !byDeadline;
  const rows = showGroups
    ? [...(list.data?.rows ?? [])].sort((a, b) => SHOWN_ORDER.indexOf(shownGroup(a)) - SHOWN_ORDER.indexOf(shownGroup(b)))
    : byDeadline
      ? // 截止日近的在前；沒有還能申請的截止日的排最後
        [...(list.data?.rows ?? [])].sort((a, b) => (a.next_deadline ?? "9999").localeCompare(b.next_deadline ?? "9999"))
      : (list.data?.rows ?? []);
  // 收起來的篩選裡，有幾個正在套用：寫在按鈕上，收起來也看得出來
  const hiddenActive = [filters.country !== ALL, filters.after, filters.before, filters.archived].filter(Boolean).length;

  return (
    <div className="space-y-5">
      <h1 className="font-heading text-3xl font-black">獎學金</h1>
      <form onSubmit={search} className="flex items-center gap-2">
        <Input
          type="search"
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          placeholder={isAdmin ? "搜尋名稱、領域或想讀的方向" : "以關鍵字搜尋名稱、提供單位或領域"}
          aria-label="搜尋獎學金（中英文都可以，例如：數據科學、DEAI）"
          className="h-13 rounded-full bg-card px-5 text-base"
        />
        <Button type="submit">搜尋</Button>
        {searching && (
          <Button
            type="button"
            variant="outline"
            onClick={() => {
              setDraft("");
              update({ q: "" });
            }}
          >
            清除
          </Button>
        )}
      </form>
      <div className="space-y-3">
        {/* 第一排：常用的篩選做成按鈕（MASTER.md 第 5 節），按一下套用，再按一下取消 */}
        <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
          <div className="flex flex-wrap gap-2" role="group" aria-label="篩選">
            <Chip pressed={filters.openOnly} onClick={() => update({ openOnly: !filters.openOnly })}>
              只看開放中
            </Chip>
            {Object.entries(DEGREE_NAMES).map(([value, label]) => (
              <Chip key={value} pressed={filters.degree === value} onClick={() => update({ degree: filters.degree === value ? ALL : value })}>
                {label}
              </Chip>
            ))}
            {/* 手機上國家、日期、已封存收起來（ADR-106），按這顆才展開；桌機一直顯示所以不需要這顆 */}
            <Chip pressed={moreOpen} expanded={moreOpen} onClick={() => setMoreOpen(!moreOpen)} className="sm:hidden">
              {moreOpen ? "收起篩選" : `更多篩選${hiddenActive ? `（${hiddenActive}）` : ""}`}
            </Chip>
          </div>
          {isAdmin && (
            <div className="flex flex-wrap items-center gap-2" role="group" aria-label="排序">
              <span className="text-sm text-muted-foreground">排序</span>
              <Chip pressed={!byDeadline} onClick={() => update({ sort: "" })}>
                依適合度
              </Chip>
              <Chip pressed={byDeadline} onClick={() => update({ sort: "deadline" })}>
                依截止日
              </Chip>
            </div>
          )}
        </div>
        {/* 第二排：國家、截止日範圍、已封存 */}
        <div className={cn("flex-wrap items-end gap-x-4 gap-y-3", moreOpen ? "flex" : "hidden sm:flex")}>
          <div className="space-y-1">
            <Label>留學國家</Label>
            <Select items={countryItems} value={filters.country} onValueChange={(value) => update({ country: value ?? ALL })}>
              <SelectTrigger className="h-11! w-44 rounded-full bg-card px-4">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {countryItems.map((item) => (
                  <SelectItem key={item.value} value={item.value}>
                    {item.label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div className="space-y-1">
            <Label htmlFor="after">截止日期從</Label>
            <Input id="after" type="date" className="h-11 rounded-full bg-card px-4" value={filters.after} onChange={(event) => update({ after: event.target.value })} />
          </div>
          <div className="space-y-1">
            <Label htmlFor="before">截止日期到</Label>
            <Input id="before" type="date" className="h-11 rounded-full bg-card px-4" value={filters.before} onChange={(event) => update({ before: event.target.value })} />
          </div>
          <Label className="flex h-11 items-center gap-2">
            <Switch checked={filters.archived} onCheckedChange={(checked) => update({ archived: checked })} />
            顯示已封存
          </Label>
        </div>
      </div>

      {isAdmin && list.data?.scores_outdated && (
        <Alert>
          <AlertTitle>評分更新中</AlertTitle>
          <AlertDescription>個人資料改過了，評分正在背景重新計算，完成後這裡會自動更新。</AlertDescription>
        </Alert>
      )}
      {list.isError && (
        <Alert variant="destructive">
          <AlertTitle>讀不到獎學金</AlertTitle>
          <AlertDescription>請重新整理頁面再試一次。（{list.error.message}）</AlertDescription>
        </Alert>
      )}
      {(auth.isLoading || list.isPending) && (
        <div className="space-y-3" aria-busy="true" aria-label="載入中">
          {[0, 1, 2].map((index) => (
            <Skeleton key={index} className="h-40 w-full rounded-2xl" />
          ))}
        </div>
      )}
      {/* 只對管理員說明：語意搜尋是管理員才有的功能，訪客不需要知道有這件事 */}
      {isAdmin && searching && list.data && !list.data.semantic && (
        <Alert>
          <AlertTitle>這次只用關鍵字搜尋</AlertTitle>
          <AlertDescription>語意搜尋暫時不能用（沒有網路或 AI 暫停中），只列出名稱、領域裡有這些字的獎學金。</AlertDescription>
        </Alert>
      )}
      {list.data && (
        <div className="flex flex-wrap items-center gap-3">
          <p className="text-sm text-muted-foreground">
            共 {list.data.rows.length} 筆
            {searching &&
              (list.data.semantic
                ? "，依和搜尋字的相關程度排序（語意搜尋最多取 30 筆）"
                : "，依關鍵字相關程度排序")}
          </p>
          {/* 有任何篩選或搜尋時，一鍵回到全部（UI 計畫 C2） */}
          {params.size > 0 && list.data.rows.length > 0 && (
            <Button
              variant="outline"
              size="sm"
              onClick={() => {
                setDraft("");
                setParams({}, { replace: true });
              }}
            >
              清除所有篩選
            </Button>
          )}
        </div>
      )}
      {list.data?.rows.length === 0 && (
        <div className="space-y-3 rounded-2xl bg-card p-8 text-center">
          <h2 className="font-heading text-xl font-bold">沒有符合條件的獎學金</h2>
          <p className="text-sm text-muted-foreground">放寬篩選條件，或換一個搜尋字再試一次。</p>
          {params.size > 0 && (
            <Button
              variant="outline"
              onClick={() => {
                setDraft("");
                setParams({}, { replace: true });
              }}
            >
              清除所有篩選
            </Button>
          )}
        </div>
      )}
      {/* 寬螢幕一排兩張；分組標題橫跨整排 */}
      <div className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,440px),1fr))] gap-5">
        {rows.map((row, index) => (
          <div key={row.id} className="contents">
            {/* 僅管理員、沒有搜尋、依適合度時，分組換了就寫一個分組標題；其他時候改在卡片上標 */}
            {showGroups && (index === 0 || shownGroup(rows[index - 1]) !== shownGroup(row)) && (
              <h2 className="col-span-full pt-3 font-heading text-lg font-bold">
                {SHOWN_GROUPS[shownGroup(row)]}
                {/* 每組幾筆（UI 計畫 C1） */}
                <span className="ml-1 font-sans text-base font-normal text-muted-foreground tabular-nums">
                  （{rows.filter((r) => shownGroup(r) === shownGroup(row)).length}）
                </span>
              </h2>
            )}
            <BoardingPass row={row} isAdmin={isAdmin} groupLabel={isAdmin && !showGroups ? SHOWN_GROUPS[shownGroup(row)] : undefined} />
          </div>
        ))}
      </div>
    </div>
  );
}

// 篩選鈕：膠囊形、高 44px；選中時是品牌色底，並用 aria-pressed 告訴螢幕閱讀器。
// expanded：這顆鈕是用來展開、收起一塊內容時才給（aria-expanded）
function Chip({ pressed, expanded, onClick, className, children }: { pressed: boolean; expanded?: boolean; onClick: () => void; className?: string; children: ReactNode }) {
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

// 所有獎學金出現過的國家，依中文名稱排序
function countriesOf(rows: Row[]): { value: string; label: string }[] {
  const names = new Map<string, string>();
  for (const row of rows) for (const country of row.countries) names.set(country.code, country.name);
  return [...names]
    .map(([value, label]) => ({ value, label }))
    .sort((a, b) => a.label.localeCompare(b.label, "zh-Hant"));
}
