import { useQuery } from "@tanstack/react-query";
import { Bell } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";

import { api, unwrap, type Schemas } from "@/api/client";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { useAuth } from "@/lib/auth";
import { CHECK_NAMES, DEGREE_LABELS, DEGREE_NAMES, nameOf } from "@/lib/labels";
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
};

const DEGREE_ITEMS = [
  { value: ALL, label: "所有學位" },
  ...Object.entries(DEGREE_NAMES).map(([value, label]) => ({ value, label })),
];

// 篩選條件存在網址參數（UI 計畫 A1）：按上一頁、重新整理、分享網址都保得住，例如 /?open=1&degree=master
const PARAM_NAMES: Record<keyof Filters, string> = {
  q: "q",
  country: "country",
  degree: "degree",
  openOnly: "open",
  after: "after",
  before: "before",
  archived: "archived",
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
  // 僅管理員且未搜尋時照分組排；公開檢視或搜尋時維持後端順序（sort 是穩定排序，同組裡維持後端的分數順序）
  const showGroups = isAdmin && !searching;
  const rows = showGroups
    ? [...(list.data?.rows ?? [])].sort((a, b) => SHOWN_ORDER.indexOf(shownGroup(a)) - SHOWN_ORDER.indexOf(shownGroup(b)))
    : (list.data?.rows ?? []);
  // 收起來的篩選裡，有幾個正在套用：寫在按鈕上，收起來也看得出來
  const hiddenActive = [filters.country !== ALL, filters.degree !== ALL, filters.after, filters.before, filters.archived].filter(Boolean).length;

  return (
    <div className="space-y-4">
      <h1 className="text-xl font-semibold">獎學金</h1>
      <form onSubmit={search} className="flex gap-2">
        <Input
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          placeholder={isAdmin ? "搜尋名稱、領域或想讀的方向" : "以關鍵字搜尋名稱、提供單位或領域"}
          aria-label="搜尋獎學金（中英文都可以，例如：數據科學、DEAI）"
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
      <div className="flex flex-wrap items-end gap-4">
        {/* contents：打開時這一組直接排進外層的 flex；手機上收起時整組隱藏 */}
        <div className={moreOpen ? "contents" : "hidden sm:contents"}>
          <div className="space-y-1">
            <Label>留學國家</Label>
            <Select items={countryItems} value={filters.country} onValueChange={(value) => update({ country: value ?? ALL })}>
              <SelectTrigger className="w-44">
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
            <Label>學位</Label>
            <Select items={DEGREE_ITEMS} value={filters.degree} onValueChange={(value) => update({ degree: value ?? ALL })}>
              <SelectTrigger className="w-32">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {DEGREE_ITEMS.map((item) => (
                  <SelectItem key={item.value} value={item.value}>
                    {item.label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div className="space-y-1">
            <Label htmlFor="after">截止日期從</Label>
            <Input id="after" type="date" value={filters.after} onChange={(event) => update({ after: event.target.value })} />
          </div>
          <div className="space-y-1">
            <Label htmlFor="before">截止日期到</Label>
            <Input id="before" type="date" value={filters.before} onChange={(event) => update({ before: event.target.value })} />
          </div>
          <Label className="flex items-center gap-2 pb-2">
            <Switch checked={filters.archived} onCheckedChange={(checked) => update({ archived: checked })} />
            顯示已封存
          </Label>
        </div>
        <Label className="flex items-center gap-2 pb-2">
          <Switch checked={filters.openOnly} onCheckedChange={(checked) => update({ openOnly: checked })} />
          只看開放中的
        </Label>
        <Button
          type="button"
          variant="outline"
          size="sm"
          className={cn("mb-1 sm:hidden", moreOpen && "bg-muted")}
          aria-expanded={moreOpen}
          onClick={() => setMoreOpen(!moreOpen)}
        >
          {moreOpen ? "收起篩選" : `更多篩選${hiddenActive ? `（${hiddenActive}）` : ""}`}
        </Button>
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
          <AlertDescription>{list.error.message}</AlertDescription>
        </Alert>
      )}
      {(auth.isLoading || list.isPending) && (
        <div className="space-y-3" aria-busy="true" aria-label="載入中">
          {[0, 1, 2].map((index) => (
            <Skeleton key={index} className="h-32 w-full rounded-xl" />
          ))}
        </div>
      )}
      {searching && list.data && !list.data.semantic && (
        <Alert>
          <AlertTitle>{isAdmin ? "這次只用關鍵字搜尋" : "公開瀏覽使用關鍵字搜尋"}</AlertTitle>
          <AlertDescription>
            {isAdmin
              ? "語意搜尋暫時不能用（沒有網路或 AI 暫停中），只列出名稱、領域裡有這些字的獎學金。"
              : "依名稱、提供單位與領域關鍵字搜尋；語意搜尋與個人化評分僅供管理員登入使用。"}
          </AlertDescription>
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
          {params.size > 0 && (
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
      {list.data?.rows.length === 0 && <p className="text-sm">沒有符合條件的獎學金，可以放寬篩選條件再試。</p>}
      {rows.map((row, index) => (
        <div key={row.id} className="space-y-2">
          {/* 僅管理員且沒有搜尋時，分組換了就寫一個分組標題；搜尋時改在卡片上標 */}
          {showGroups && (index === 0 || shownGroup(rows[index - 1]) !== shownGroup(row)) && (
            <h2 className="pt-4 text-base font-semibold">
              {SHOWN_GROUPS[shownGroup(row)]}
              {/* 每組幾筆（UI 計畫 C1） */}
              <span className="ml-1 font-normal text-muted-foreground tabular-nums">
                （{rows.filter((r) => shownGroup(r) === shownGroup(row)).length}）
              </span>
            </h2>
          )}
          <ScholarshipCard row={row} showGroup={isAdmin && searching} isAdmin={isAdmin} />
        </div>
      ))}
    </div>
  );
}

function ScholarshipCard({ row, showGroup, isAdmin }: { row: Row; showGroup: boolean; isAdmin: boolean }) {
  const navigate = useNavigate();
  const flags = [
    ...row.unclear.map((check) => `${nameOf(CHECK_NAMES, check)}待確認`),
    ...row.failed.map((check) => `${nameOf(CHECK_NAMES, check)}不符合`),
  ];
  return (
    // 整張卡片可點（UI 計畫 A2）：點卡片任何地方都進詳細頁；鍵盤與螢幕閱讀器仍用標題連結，只停一次。
    // 不用「連結的 ::after 蓋住整張卡片」：CardHeader 是 container，會把 ::after 限制在標題那一塊
    <Card
      size="sm"
      onClick={() => {
        if (window.getSelection()?.toString()) return; // 正在選取文字（例如複製名稱）時不換頁
        navigate(`/scholarships/${row.id}`, { state: { fromList: true } });
      }}
      className="cursor-pointer transition-colors hover:bg-muted/50 has-[a:focus-visible]:ring-2 has-[a:focus-visible]:ring-ring"
    >
      <CardHeader>
        <CardTitle>
          <Link
            to={`/scholarships/${row.id}`}
            state={{ fromList: true }}
            onClick={(event) => event.stopPropagation()}
            className="outline-none"
          >
            {row.name}
          </Link>
        </CardTitle>
        <CardDescription>{[row.name_zh, row.provider].filter(Boolean).join("｜")}</CardDescription>
        {isAdmin && (
          <CardAction className="flex items-center gap-1.5">
            {row.has_unseen_changes && (
              <Badge variant="destructive" aria-label="有未讀變更" className="gap-1">
                <Bell className="size-3" aria-hidden="true" />
                有更新
              </Badge>
            )}
            <Badge variant={row.score === null ? "outline" : "default"} className="tabular-nums">
              {row.score === null ? "未評分" : `${Math.round(row.score)} 分`}
            </Badge>
          </CardAction>
        )}
      </CardHeader>
      <CardContent className="space-y-2 text-sm">
        <div className="flex flex-wrap gap-2">
          {showGroup && <Badge variant="secondary">{SHOWN_GROUPS[shownGroup(row)]}</Badge>}
          {row.stale && <Badge variant="destructive">最近一次截止日在兩年前，官網可能沒更新</Badge>}
          {row.status === "archived" && <Badge variant="secondary">已封存</Badge>}
          {flags.map((flag) => (
            <Badge key={flag} variant="outline">
              {flag}
            </Badge>
          ))}
          <span className="text-muted-foreground">
            {row.degrees.map((degree) => nameOf(DEGREE_LABELS, degree)).join("、")}｜
            {row.countries.map((country) => country.name).join("、") || "國家沒寫"}
          </span>
        </div>
        {/* 一律寫「申請日期」，不分有沒有填個人資料；後端已先挑適合你的那一輪（ADR-077，11-04 修改） */}
        {/* 沒有申請期時寫原因（ADR-119），例如「不用另外申請：符合條件就自動給」；
            有申請期但沒有適合你的那一輪時，寫評分的時間原因（例如「適用你的申請期都已截止」） */}
        <p className="tabular-nums">申請日期：{row.deadline_line ?? row.no_date_text ?? row.time_reason ?? "官網沒寫"}</p>
        {row.amount_headline && <p>補助：{row.amount_headline}</p>}
        {row.category && row.category !== row.name && (
          <p className="text-muted-foreground">分數來自類別：{row.category}</p>
        )}
      </CardContent>
    </Card>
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
