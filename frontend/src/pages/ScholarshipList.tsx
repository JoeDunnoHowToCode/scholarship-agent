import { Popover } from "@base-ui/react/popover";
import { Select as SelectPrimitive } from "@base-ui/react/select";
import { useQuery } from "@tanstack/react-query";
import { ChevronDown } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useLocation, useSearchParams } from "react-router";

import { api, unwrap, type Schemas } from "@/api/client";
import { BoardingPass } from "@/components/boarding-pass";
import { Chip } from "@/components/chip";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectGroup, SelectItem, SelectLabel } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { useAuth } from "@/lib/auth";
import { DEGREE_NAMES } from "@/lib/labels";
import { REGION_NAMES, regionsOf, type Region } from "@/lib/regions";
import { daysBetween, parseDeadline, taipeiDate } from "@/lib/trip";
import { cn } from "@/lib/utils";

type Row = Schemas["ScholarshipRow"];
type Degree = "bachelor" | "master" | "phd";
type Tie = "portable" | "school" | "programme";

// 「適用範圍」選單：獎學金可以用在哪裡（API 的 tie）
const TIE_FILTERS: Record<Tie, string> = { portable: "可帶去多所學校", school: "只限學校", programme: "只限學程" };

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

// 依截止日分組（issue #113）：天數和卡片上的「剩 N 天」同一個算法（台灣時間的今天、卡片上那一行的截止日）。
// 卡片上沒有「剩 N 天」的（沒有日期、已截止、只是預估）算「還沒有截止日」
function daysLeft(row: Row): number | null {
  const deadline = parseDeadline(row.deadline_line);
  return deadline?.left ? daysBetween(taipeiDate(new Date()), deadline.date) : null;
}
const SOON = 30; // 幾天內算快截止：分組標題與快速篩選共用
function deadlineGroup(days: number | null): string {
  if (days === null) return "還沒有截止日";
  if (days <= SOON) return "30 天內截止";
  return days <= 90 ? "3 個月內截止" : "之後";
}

// 排序（issue #187）：網址的 sort= 用左邊的代號
const SORTS = { relevance: "相關程度", fit: "依適合度", deadline: "即將截止", funding: "補助額度", newest: "最新收錄" } as const;
type Sort = keyof typeof SORTS;

// 目前能用的排序；第一個是預設，預設不寫進網址。「相關程度」有搜尋字才有；
// 「依適合度」要有評分，只有管理員沒搜尋時有
function sortsFor(isAdmin: boolean, searching: boolean): Sort[] {
  return [...(searching ? (["relevance"] as const) : isAdmin ? (["fit"] as const) : []), "deadline", "funding", "newest"];
}

// 補助額度由高到低；全額含生活費和只有生活費同級。不比金額大小：每月、總額、第一年不能直接比
const FUNDING_RANK: Record<Row["funding_level"], number> = { full_living: 0, living: 0, tuition_full: 1, amount: 2, partial: 3, unknown: 4 };

// 收錄的那一天（台灣日期）；沒有收錄時間是空字串，排在所有日期後面
const listedDay = (row: Row) => (row.listed_at ? taipeiDate(new Date(row.listed_at)) : "");

// 一次多顯示幾張卡（issue #113）：後端一次給全部，前端分批畫，手機頁面不會一打開就十萬像素高
const PAGE = 20;

// 這一筆瀏覽紀錄上次顯示到第幾張；沒記過就是 20
const savedCount = (key: string) => Number(sessionStorage.getItem(`list-shown:${key}`)) || PAGE;

// 下拉選單的「全部」：API 收到時當成沒有篩選
const ALL = "all";

const UK = "GB";

type MenuGroup = { title?: string; items: { value: string; label: string }[] };
// 第一項是「不限」，後面照 names 的順序
const menuOf = (names: Record<string, string>): MenuGroup[] => [{ items: [{ value: ALL, label: "不限" }, ...Object.entries(names).map(([value, label]) => ({ value, label }))] }];
const DEGREE_MENU = menuOf(DEGREE_NAMES);
const FUNDING_MENU = menuOf({ full: "全額含生活費" });
const TIE_MENU = menuOf(TIE_FILTERS);

// 搜不到、也沒有別的條件可以放寬時，給訪客直接點的搜尋例子（#112）
const EXAMPLES = ["德國", "碩士", "資工"];

type Filters = {
  q: string;
  country: string;
  degree: string;
  openOnly: boolean;
  after: string;
  before: string;
  archived: boolean;
  tie: string;
  full: boolean; // 快速篩選：全額含生活費
  soon: boolean; // 快速篩選：30 天內截止
  region: string; // 快速篩選：地區的代號（REGION_NAMES）；空字串是不限
  sort: string; // 排序的代號（SORTS）；空字串是預設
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
  tie: "tie",
  full: "full",
  soon: "soon",
  region: "region",
  sort: "sort",
};

function filtersFrom(params: URLSearchParams): Filters {
  return {
    q: params.get("q") ?? "",
    country: params.get("country") ?? ALL,
    degree: params.get("degree") ?? ALL,
    openOnly: params.get("open") !== "0", // 預設開（issue #113）；關掉時網址寫 open=0，舊網址的 open=1 照樣是開
    after: params.get("after") ?? "",
    before: params.get("before") ?? "",
    archived: params.get("archived") === "1",
    tie: params.get("tie") ?? "",
    full: params.get("full") === "1",
    soon: params.get("soon") === "1",
    region: params.get("region") ?? "",
    sort: params.get("sort") ?? "",
  };
}

// 預設值（空字串、「全部」、關閉；「只看開放中」是開）不寫進網址，網址保持乾淨
function paramsFrom(filters: Filters): URLSearchParams {
  const params = new URLSearchParams();
  for (const [key, name] of Object.entries(PARAM_NAMES) as [keyof Filters, string][]) {
    const value = filters[key];
    if (key === "openOnly") {
      if (!value) params.set(name, "0");
    } else if (value === true) params.set(name, "1");
    else if (typeof value === "string" && value !== "" && value !== ALL) params.set(name, value);
  }
  return params;
}

export default function ScholarshipList() {
  const auth = useAuth();
  const isAdmin = auth.isAdmin;
  const [params, setParams] = useSearchParams();
  const filters = filtersFrom(params);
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
    tie: (filters.tie || undefined) as Tie | undefined,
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
  const countryItems = countriesOf(everything.data?.rows ?? []);
  // 「地點」選單只列全部資料裡出現過的；英國放在最上面，不在國家裡重複
  const uk = countryItems.filter((item) => item.value === UK);
  const regionsInData = new Set((everything.data?.rows ?? []).flatMap((row) => regionsOf(row.countries)));
  const regions = (Object.keys(REGION_NAMES) as Region[]).filter((region) => regionsInData.has(region));
  // 看不懂的地區當成不限
  const region = (Object.keys(REGION_NAMES) as Region[]).find((name) => name === filters.region);
  const places: MenuGroup[] = [
    { items: [{ value: ALL, label: "所有地點" }] },
    { title: "地區", items: [...uk, ...regions.map((name) => ({ value: `region:${name}`, label: REGION_NAMES[name] }))] },
    { title: "國家", items: countryItems.filter((item) => item.value !== UK) },
  ];
  // replace：改篩選不多留一筆瀏覽紀錄，上一頁直接回到上一個頁面
  const update = (change: Partial<Filters>) => {
    const next = { ...filters, ...change };
    if (next.sort === sortsFor(isAdmin, next.q !== "")[0]) next.sort = "";
    setParams(paramsFrom(next), { replace: true });
  };
  // 後端從搜尋字認出國家、學位時（#112），把它們搬到網址的篩選上，搜尋字只留剩下的字：
  // 例如 ?q=德國碩士 → ?country=DE&degree=master。篩選列就會顯示「德國」「碩士」，訪客看得到、也能自己取消。
  // 首頁的搜尋也是轉到 ?q=，所以兩邊行為一樣；以前分享出去的 ?q= 連結也照樣能用
  const understood = list.data?.understood;
  useEffect(() => {
    if (!understood || !filters.q) return;
    if (!understood.country && !understood.degree && understood.q === filters.q) return;
    update({ q: understood.q, country: understood.country ?? filters.country, degree: understood.degree ?? filters.degree });
    // 只在後端回傳新的解讀時搬一次（不跟著 filters 重跑）
  }, [understood]);
  // 網址上的搜尋字變了（上面搬走國家、點了下面的連結），搜尋框跟著換
  useEffect(() => setDraft(filters.q), [filters.q]);
  const search = (event: FormEvent) => {
    event.preventDefault();
    update({ q: draft.trim() });
  };
  const searching = filters.q !== "";
  // 看不懂、或目前不能用的 sort 當成預設
  const sorts = sortsFor(isAdmin, searching);
  const sort = sorts.find((name) => name === filters.sort) ?? sorts[0];
  // 管理員依適合度時照分組排（sort 是穩定排序，同組裡維持後端的分數順序）
  const showGroups = sort === "fit";
  // 依截止日時依剩幾天分組
  const byDays = sort === "deadline";
  const days = new Map((list.data?.rows ?? []).map((row) => [row.id, daysLeft(row)]));
  // 剩越少越前面，沒有「剩 N 天」的在後；同一天再比 next_deadline
  const compareDeadline = (a: Row, b: Row) =>
    (days.get(a.id) ?? Infinity) - (days.get(b.id) ?? Infinity) || (a.next_deadline ?? "9999").localeCompare(b.next_deadline ?? "9999");
  const comparers: Record<Sort, (a: Row, b: Row) => number> = {
    relevance: () => 0, // 維持後端給的順序
    fit: (a, b) => SHOWN_ORDER.indexOf(shownGroup(a)) - SHOWN_ORDER.indexOf(shownGroup(b)),
    deadline: compareDeadline,
    funding: (a, b) => FUNDING_RANK[a.funding_level] - FUNDING_RANK[b.funding_level] || compareDeadline(a, b),
    newest: (a, b) => listedDay(b).localeCompare(listedDay(a)) || compareDeadline(a, b),
  };
  // 快速篩選在前端篩，不多打 API；筆數、分組、分批顯示都用篩過的
  const found = (list.data?.rows ?? []).filter(
    (row) =>
      (!filters.full || row.funding_level === "full_living") &&
      (!filters.soon || (days.get(row.id) ?? Infinity) <= SOON) &&
      (!region || regionsOf(row.countries).includes(region)),
  );
  const rows = [...found].sort(comparers[sort]);
  // 顯示到第幾張：記在目前這一筆瀏覽紀錄（location.key）上；改篩選會換一筆紀錄，就從 20 張重新開始。
  // 也存進 sessionStorage：點進詳細頁時這一頁會被拆掉，按上一頁回來先把張數恢復，瀏覽器才捲得回原位
  const { key } = useLocation();
  const [more, setMore] = useState(() => ({ key, count: savedCount(key) }));
  const shown = more.key === key ? more.count : savedCount(key);
  const showMore = () => setMore((current) => ({ key, count: (current.key === key ? current.count : savedCount(key)) + PAGE }));
  useEffect(() => sessionStorage.setItem(`list-shown:${key}`, String(shown)), [key, shown]);
  const visible = rows.slice(0, shown);
  // 往下滑自動載入：最下面的「再顯示 20 筆」離畫面底部 600px 內就自動按一次。
  // 每次多顯示後重新監看：新的監看會先回報一次目前位置，按鈕還在附近（例如螢幕很高）就再載入一批
  const moreButton = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    const button = moreButton.current;
    if (!button || typeof IntersectionObserver === "undefined") return; // 測試用的假瀏覽器（jsdom）沒有，只留按鈕
    const observer = new IntersectionObserver((entries) => entries[0].isIntersecting && showMore(), { rootMargin: "0px 0px 600px 0px" });
    observer.observe(button);
    return () => observer.disconnect();
  }, [key, shown, rows.length]);
  // 每張卡片屬於哪個分組標題；不分組時是 null
  const groupOf = showGroups
    ? (row: Row) => SHOWN_GROUPS[shownGroup(row)]
    : byDays
      ? (row: Row) => deadlineGroup(days.get(row.id) ?? null)
      : null;
  // 「截止」選單裡正在套用的條件：寫在按鈕上，沒點開也看得出來
  const deadlineChosen = [filters.openOnly && "開放中", filters.soon && "30 天內", (filters.after || filters.before) && "日期範圍", filters.archived && "含已封存"].filter(Boolean);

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
        {/* 每一類篩選一個選單，排序另外放（issue #187，使用者選 B） */}
        <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
          <div className="flex flex-wrap gap-2" role="group" aria-label="篩選">
            <FilterMenu
              name="地點"
              groups={places}
              value={filters.country === ALL && region ? `region:${region}` : filters.country}
              onChange={(value) => update(value.startsWith("region:") ? { country: ALL, region: value.slice(7) } : { country: value, region: "" })}
            />
            <FilterMenu name="學位" groups={DEGREE_MENU} value={filters.degree} onChange={(degree) => update({ degree })} />
            <FilterMenu name="補助" groups={FUNDING_MENU} value={filters.full ? "full" : ALL} onChange={(value) => update({ full: value === "full" })} />
            {/* 截止：可以同時選好幾項，所以不是單選的下拉選單，點開是一小塊面板 */}
            <Popover.Root>
              <Popover.Trigger className={menuStyle(deadlineChosen.length > 0)}>
                {deadlineChosen.length === 0 ? "截止" : `截止：${deadlineChosen.length === 1 ? deadlineChosen[0] : `${deadlineChosen.length} 項`}`}
                <ChevronDown aria-hidden className="size-4 shrink-0" />
              </Popover.Trigger>
              <Popover.Portal>
                <Popover.Positioner align="start" sideOffset={4} className="isolate z-50">
                  <Popover.Popup aria-label="截止" className="w-72 space-y-3 rounded-2xl bg-popover p-4 text-popover-foreground shadow-md ring-1 ring-foreground/10 outline-none">
                    <div className="flex flex-wrap gap-2">
                      <Chip pressed={filters.openOnly} onClick={() => update({ openOnly: !filters.openOnly })}>
                        只看開放中
                      </Chip>
                      <Chip pressed={filters.soon} onClick={() => update({ soon: !filters.soon })}>
                        30 天內截止
                      </Chip>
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
                  </Popover.Popup>
                </Popover.Positioner>
              </Popover.Portal>
            </Popover.Root>
            <FilterMenu name="適用範圍" groups={TIE_MENU} value={filters.tie || ALL} onChange={(value) => update({ tie: value === ALL ? "" : value })} />
          </div>
          {/* 手機上另起一列、用線隔開；桌機放在同一列的右邊 */}
          <div className="w-full border-t border-border pt-3 sm:ml-auto sm:w-auto sm:border-0 sm:pt-0">
            <FilterMenu plain name="排序" groups={[{ items: sorts.map((name) => ({ value: name, label: SORTS[name] })) }]} value={sort} onChange={(name) => update({ sort: name })} />
          </div>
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
            共 {rows.length} 筆
            {/* 搜尋字被認成領域分類（issue #134，例如 AI → 人工智慧）：沒有對應的篩選按鈕，用文字說明只列了什麼 */}
            {searching && understood && understood.tags.length > 0 && `，只列${understood.tags.map((tag) => `「${tag}」`).join("加")}領域的獎學金`}
            {sort === "relevance" && (list.data.semantic ? "，依和搜尋字的相關程度排序" : "，依關鍵字相關程度排序")}
            {searching && list.data.semantic && "（語意搜尋最多取 30 筆）"}
          </p>
          {/* 有任何篩選或搜尋時，一鍵回到全部（UI 計畫 C2） */}
          {params.size > 0 && rows.length > 0 && (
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
      {list.data && rows.length === 0 && (
        <div className="space-y-3 rounded-2xl bg-card p-8 text-center">
          <h2 className="font-heading text-xl font-bold">這條航線暫時沒人出錢，換個關鍵字試試？</h2>
          <p className="text-sm text-muted-foreground">放寬篩選條件，或換一個搜尋字再試一次。</p>
          {/* 搜不到時的出路（#112）：好幾個條件加起來才 0 筆，列出每個條件單獨有幾筆；不然給幾個搜尋例子 */}
          {list.data.alternatives.length > 0 ? (
            <ul>
              {list.data.alternatives.map((alternative) => (
                <li key={alternative.kind}>
                  <Link to={alternativeLink(alternative)} className="inline-flex h-11 items-center font-bold text-highlight underline-offset-4 hover:underline">
                    {alternativeLabel(alternative, countryItems)}的有 {alternative.count} 筆
                  </Link>
                </li>
              ))}
            </ul>
          ) : (
            <p className="flex flex-wrap items-center justify-center gap-x-3 text-sm">
              可以試試
              {EXAMPLES.map((example) => (
                <Link key={example} to={`/scholarships?${new URLSearchParams({ q: example })}`} className="inline-flex h-11 items-center font-bold text-highlight underline-offset-4 hover:underline">
                  {example}
                </Link>
              ))}
            </p>
          )}
          {params.size > 0 && (
            <Button
              variant="outline"
              onClick={() => {
                setDraft("");
                setParams({}, { replace: true });
              }}
            >
              清除篩選條件
            </Button>
          )}
        </div>
      )}
      {/* 卡片標題是 h3（首頁也用同一張卡片，放在 h2「開放申請中」下面）。沒有分組標題時補一個只給螢幕閱讀器的 h2，
          標題層級才不會從 h1 跳到 h3；畫面上看不到 */}
      {!groupOf && rows.length > 0 && <h2 className="sr-only">獎學金列表</h2>}
      {/* 寬螢幕一排兩張；分組標題橫跨整排 */}
      <div className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,440px),1fr))] gap-5">
        {visible.map((row, index) => (
          <div key={row.id} className="contents">
            {/* 分組換了就寫一個分組標題（管理員依適合度，或依截止日）；管理員的適合度分組在其他時候改在卡片上標 */}
            {groupOf && (index === 0 || groupOf(rows[index - 1]) !== groupOf(row)) && (
              <h2 className="col-span-full pt-3 font-heading text-lg font-bold">
                {groupOf(row)}
                {/* 每組幾筆（UI 計畫 C1） */}
                <span className="ml-1 font-sans text-base font-normal text-muted-foreground tabular-nums">
                  （{rows.filter((r) => groupOf(r) === groupOf(row)).length}）
                </span>
              </h2>
            )}
            <BoardingPass row={row} isAdmin={isAdmin} groupLabel={isAdmin && !showGroups ? SHOWN_GROUPS[shownGroup(row)] : undefined} />
          </div>
        ))}
      </div>
      {/* 還有沒顯示的：寫出顯示了幾筆，按鈕給鍵盤與螢幕閱讀器用，也是自動載入的觸發點。新卡片直接出現、沒有動畫 */}
      {rows.length > shown && (
        <div className="flex flex-col items-center gap-2">
          <p className="text-sm text-muted-foreground tabular-nums">
            已顯示 {shown} / {rows.length} 筆
          </p>
          <Button ref={moreButton} variant="outline" onClick={showMore}>
            再顯示 {PAGE} 筆
          </Button>
        </div>
      )}
    </div>
  );
}


// 一類篩選一個選單（issue #187）：沒選時只寫類別名稱，選了就寫「地點：德國」並換成選中的顏色。
// plain：排序一定有選一種，不算篩選，所以不換顏色
function FilterMenu({ plain = false, name, groups, value, onChange }: { plain?: boolean; name: string; groups: MenuGroup[]; value: string; onChange: (value: string) => void }) {
  const items = groups.flatMap((group) => group.items);
  const chosen = value !== ALL;
  return (
    <Select items={items} value={value} onValueChange={(next) => onChange(next ?? ALL)}>
      <SelectPrimitive.Trigger aria-label={name} className={menuStyle(chosen && !plain)}>
        {chosen ? `${name}：${items.find((item) => item.value === value)?.label ?? value}` : name}
        <ChevronDown aria-hidden className="size-4 shrink-0" />
      </SelectPrimitive.Trigger>
      <SelectContent align="start" alignItemWithTrigger={false} className="w-auto min-w-(--anchor-width)">
        {groups
          .filter((group) => group.items.length > 0)
          .map((group) => (
            <SelectGroup key={group.title ?? ""}>
              {group.title && <SelectLabel>{group.title}</SelectLabel>}
              {group.items.map((item) => (
                <SelectItem key={item.value} value={item.value} className="min-h-11">
                  {item.label}
                </SelectItem>
              ))}
            </SelectGroup>
          ))}
      </SelectContent>
    </Select>
  );
}

// 選單按鈕的樣子：和 Chip 一樣是 44px 高的膠囊，選中的顏色也一樣
const menuStyle = (chosen: boolean) =>
  cn(
    "flex h-11 cursor-pointer items-center gap-1.5 rounded-full border px-4 text-sm whitespace-nowrap outline-none focus-visible:ring-2 focus-visible:ring-ring",
    chosen
      ? "border-primary bg-primary font-bold text-primary-foreground dark:border-brand-text dark:bg-brand-text dark:text-background"
      : "border-border bg-card hover:border-brand-text",
  );

type Alternative = Schemas["Alternative"];

// 只套這一個條件的列表網址，例如 /scholarships?country=DE&open=0
// 後端的筆數不含「只看開放中」，網址沒寫 open 時預設是開的（#113），所以其他條件要寫 open=0 筆數才對得上
function alternativeLink(alternative: Alternative): string {
  if (alternative.kind === "open_only") return "/scholarships?open=1";
  return `/scholarships?${new URLSearchParams({ [alternative.kind]: alternative.value, open: "0" })}`;
}

// 條件寫成一句話的開頭，例如「可以去德國」「收碩士」；國名用國家選單的中文名
function alternativeLabel(alternative: Alternative, countryItems: { value: string; label: string }[]): string {
  if (alternative.kind === "country") return `可以去${countryItems.find((item) => item.value === alternative.value)?.label ?? alternative.value}`;
  if (alternative.kind === "degree") return `收${DEGREE_NAMES[alternative.value] ?? alternative.value}`;
  if (alternative.kind === "q") return `和「${alternative.value}」有關`;
  return "開放中";
}

// 所有獎學金出現過的國家，依中文名稱排序
function countriesOf(rows: Row[]): { value: string; label: string }[] {
  const names = new Map<string, string>();
  for (const row of rows) for (const country of row.countries) names.set(country.code, country.name);
  return [...names]
    .map(([value, label]) => ({ value, label }))
    .sort((a, b) => a.label.localeCompare(b.label, "zh-Hant"));
}
