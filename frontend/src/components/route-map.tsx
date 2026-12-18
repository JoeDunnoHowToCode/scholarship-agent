// 訪客首頁的航線大圖（MASTER.md 第 8 節）：從台北飛向歐洲幾個城市的航線。
// 純裝飾，所以 aria-hidden（螢幕閱讀器會略過）。寬螢幕與手機各一張構圖，用 640px 斷點切換顯示哪一張。
// 圖一律完整顯示（meet），不裁切：任何寬度五個城市都看得到；經緯線故意畫得比圖大，並讓它超出圖的範圍
// （overflow-visible），所以大圖區再寬再高，背景的線都鋪得滿。
// 兩張圖都有 route-map 這個 class，測試用它找到地圖（大圖區裡還有暫停鈕的小圖示，也是 svg）。
// 顏色用樣式變數：--primary-foreground 是米白、--route 是亮橘；大圖在淺色與深色模式下相同。

import { Pause, Play } from "lucide-react";
import { useState, type CSSProperties, type PointerEvent } from "react";

// 打開首頁時，每隔幾秒發射一條
const LAUNCH_GAP = 0.4;
// 台北的感應範圍用的代號：四條一起飛（城市的代號是它在 cities 裡排第幾個）
const ALL_ROUTES = "all";

const LINES = { fill: "none", stroke: "var(--primary-foreground)" } as const;
// 俯視的飛機剪影，機頭朝右（x 正方向），中心在 (0, 0)；offset-rotate: auto 會把機頭轉向航線前進的方向
const PLANE = "M11 0C11-1.1 9.6-1.7 8-1.7H3.2L-2.2-9.5H-4.6L-1.9-1.7H-6.4L-8.6-4.4H-10.4L-9 0L-10.4 4.4H-8.6L-6.4 1.7H-1.9L-4.6 9.5H-2.2L3.2 1.7H8C9.6 1.7 11 1.1 11 0Z";
// 每架飛機（順序同 cities）：飛一趟幾秒、起點錯開幾秒、減少動態效果時停在航線的百分之幾。延遲是負的，表示一打開就已經飛了那麼久，
// 所以淡入時四架散在航線上不同的位置，不會擠在台北
const CRUISES = [
  { time: 20, start: -6, rest: "32%" },
  { time: 23, start: -16, rest: "66%" },
  { time: 26, start: -12, rest: "48%" },
  { time: 18, start: -3, rest: "20%" },
];
const LABELS = { fill: "var(--primary-foreground)", fontFamily: "var(--font-mono)", fontWeight: 500 } as const;

// 一個點：圓心的位置，加上名稱與名稱的位置
type Place = { label: string; x: number; y: number; labelX: number; labelY: number };
// 一張構圖。cities 的順序就是發射的順序；path 是從台北飛到那個城市的弧線
type Layout = {
  viewBox: string;
  ellipses: { cx: number; cy: number; rx: number; ry: number }[];
  meridians: string;
  dash: string;
  dotRadius: number;
  hitRadius: number; // 城市點的感應範圍（半徑）
  fontSize: number;
  letterSpacing: number;
  planeScale: number; // 飛機放大幾倍（剪影本身約 22 個座標單位寬）
  home: Place & { radius: number; ring: number };
  cities: (Place & { path: string })[];
};

// 寬螢幕：橫式
const WIDE: Layout = {
  viewBox: "0 -24 1200 664",
  ellipses: [
    { cx: 600, cy: 760, rx: 980, ry: 620 },
    { cx: 600, cy: 760, rx: 820, ry: 500 },
    { cx: 600, cy: 760, rx: 660, ry: 380 },
  ],
  meridians: "M600 -640V1280M180 -640L540 1280M1020 -640L660 1280M-170 -640L460 1280M1370 -640L740 1280",
  dash: "1 9",
  dotRadius: 5,
  hitRadius: 16,
  fontSize: 13,
  letterSpacing: 1.5,
  planeScale: 1.15,
  home: { label: "TAIPEI", x: 1090, y: 520, labelX: 1040, labelY: 562, radius: 7, ring: 16 },
  cities: [
    { label: "PARIS", x: 330, y: 205, labelX: 296, labelY: 186, path: "M1090 520Q700 110 330 205" },
    { label: "AMSTERDAM", x: 450, y: 145, labelX: 412, labelY: 127, path: "M1090 520Q735 112 450 145" },
    { label: "BERLIN", x: 560, y: 130, labelX: 574, labelY: 118, path: "M1090 520Q840 90 560 130" },
    { label: "STOCKHOLM", x: 640, y: 78, labelX: 656, labelY: 70, path: "M1090 520Q900 20 640 78" },
  ],
};

// 手機：直式，五個城市都在畫面上半部，下半部留給標題
const PHONE: Layout = {
  viewBox: "0 0 390 656",
  ellipses: [
    { cx: 195, cy: 700, rx: 520, ry: 640 },
    { cx: 195, cy: 700, rx: 400, ry: 520 },
    { cx: 195, cy: 700, rx: 280, ry: 400 },
  ],
  meridians: "M195 -656V1312M20 -656L170 1312M370 -656L220 1312",
  dash: "1 8",
  dotRadius: 4.5,
  hitRadius: 23,
  fontSize: 12,
  letterSpacing: 1.2,
  planeScale: 0.85,
  home: { label: "TAIPEI", x: 338, y: 286, labelX: 254, labelY: 290, radius: 6.5, ring: 15 },
  cities: [
    { label: "PARIS", x: 56, y: 196, labelX: 34, labelY: 222, path: "M338 286Q170 120 56 196" },
    { label: "AMSTERDAM", x: 120, y: 150, labelX: 56, labelY: 136, path: "M338 286Q238 112 120 150" },
    { label: "BERLIN", x: 196, y: 140, labelX: 186, labelY: 126, path: "M338 286Q290 130 196 140" },
    { label: "STOCKHOLM", x: 270, y: 112, labelX: 282, labelY: 106, path: "M338 286Q330 150 270 112" },
  ],
};

export function RouteMap() {
  // 飛機一直巡航，所以要能暫停（WCAG 2.2.2）。只暫停飛機；不記住，重新整理後恢復飛行。
  // 減少動態效果時飛機本來就不動，沒有東西可停，所以按鈕不顯示（motion-reduce:hidden）
  const [paused, setPaused] = useState(false);
  // 和前面的 class 之間留空白：黏在一起（sm:block${...}）時 Tailwind 認不出 sm:block，不會產生那條樣式
  const pausedClass = paused ? "planes-paused" : "";
  return (
    <>
      <RouteMapSvg layout={WIDE} preserveAspectRatio="xMidYMid meet" className={`route-map absolute inset-0 hidden size-full overflow-visible sm:block ${pausedClass}`} />
      <RouteMapSvg layout={PHONE} preserveAspectRatio="xMidYMin meet" className={`route-map absolute inset-0 size-full overflow-visible sm:hidden ${pausedClass}`} />
      {/* 只有圖示的按鈕要有 aria-label，螢幕閱讀器才唸得出來；size-11 是 44px，手指好按 */}
      <button
        type="button"
        aria-label={paused ? "繼續飛機動畫" : "暫停飛機動畫"}
        onClick={() => setPaused(!paused)}
        className="absolute right-4 bottom-4 flex size-11 cursor-pointer items-center justify-center rounded-full border border-primary-foreground/45 bg-primary/70 text-primary-foreground outline-none hover:bg-primary-foreground/10 focus-visible:ring-2 focus-visible:ring-route motion-reduce:hidden"
      >
        {paused ? <Play className="size-4 fill-current" aria-hidden="true" /> : <Pause className="size-4 fill-current" aria-hidden="true" />}
      </button>
    </>
  );
}

// 城市名稱外圍的方框，四邊各多留 8。等寬字每個字寬是字級的 0.6 倍，所以用字數就算得出寬度
const labelBox = (place: Place, { fontSize, letterSpacing }: Layout) => ({
  x: place.labelX - 8,
  y: place.labelY - fontSize - 8,
  width: place.label.length * (fontSize * 0.6 + letterSpacing) + 16,
  height: fontSize + 16,
});

// 這個感應範圍屬於哪條航線；不是感應範圍就回傳 undefined
const routeOf = (target: EventTarget | null) => (target instanceof SVGElement ? target.dataset.route : undefined);

function RouteMapSvg({ layout, preserveAspectRatio, className }: { layout: Layout; preserveAspectRatio: string; className: string }) {
  const { home, cities } = layout;
  // 每條航線重飛過幾次。0 是剛打開首頁的那一次，要依序出發；之後都是馬上出發
  const [replays, setReplays] = useState(() => cities.map(() => 0));

  // 滑鼠移進（或手指點到）感應範圍時重飛。relatedTarget 是滑鼠剛離開的東西：
  // 從城市點移到同一條線上，兩邊的 data-route 一樣，就不重播
  const replay = (event: PointerEvent<SVGGElement>) => {
    const route = routeOf(event.target);
    if (route === routeOf(event.relatedTarget)) return;
    setReplays((all) => all.map((count, index) => (route === ALL_ROUTES || route === String(index) ? count + 1 : count)));
  };
  return (
    <svg aria-hidden="true" viewBox={layout.viewBox} preserveAspectRatio={preserveAspectRatio} className={className}>
      {/* 淡色的經緯線 */}
      <g {...LINES} strokeOpacity="0.1" strokeWidth="1">
        {layout.ellipses.map((ellipse) => (
          <ellipse key={ellipse.rx} {...ellipse} />
        ))}
        <path d={layout.meridians} />
      </g>
      {/* 虛線航線：一直都在 */}
      <g {...LINES} strokeOpacity="0.5" strokeWidth="2" strokeLinecap="round" strokeDasharray={layout.dash}>
        {cities.map((city) => (
          <path key={city.label} d={city.path} />
        ))}
      </g>
      <g fill="var(--primary-foreground)">
        {cities.map((city) => (
          <circle key={city.label} cx={city.x} cy={city.y} r={layout.dotRadius} />
        ))}
      </g>
      {/* 飛行：亮橘線疊在虛線上面，亮橘點疊在城市點上面，平常都看不見，播動畫時才出現（見 index.css 的 .route-line）。
          pathLength=1 讓「畫出來」的動畫不用知道線有多長。
          key 換了，React 會丟掉舊的、畫一個新的，CSS 動畫就從頭播一次 */}
      {cities.map((city, index) => (
        <g key={`${city.label} ${replays[index]}`} style={{ "--route-delay": `${replays[index] ? 0 : index * LAUNCH_GAP}s` } as CSSProperties}>
          <path className="route-line" pathLength="1" d={city.path} fill="none" stroke="var(--route)" strokeWidth="2.5" strokeLinecap="round" />
          <circle className="route-dot" cx={city.x} cy={city.y} r={layout.dotRadius} fill="var(--route)" />
        </g>
      ))}
      {/* 巡航的飛機（見 index.css 的 .route-plane）：沿著同一條弧線（offset-path）從台北飛向城市，一直循環。
          整層不接收滑鼠，不會擋到下面的感應範圍 */}
      <g className="route-planes" pointerEvents="none">
        {cities.map((city, index) => (
          <g
            key={city.label}
            className="route-plane"
            style={{ offsetPath: `path("${city.path}")`, "--plane-time": `${CRUISES[index].time}s`, "--plane-start": `${CRUISES[index].start}s`, offsetDistance: CRUISES[index].rest } as CSSProperties}
          >
            <path d={PLANE} transform={`scale(${layout.planeScale})`} fill="var(--primary-foreground)" stroke="var(--primary)" strokeWidth="2.5" strokeLinejoin="round" paintOrder="stroke" />
          </g>
        ))}
      </g>
      {/* 台北的點畫在飛行線後面（＝疊在上面），線才不會壓到它 */}
      <circle cx={home.x} cy={home.y} r={home.radius} fill="var(--primary-foreground)" />
      <circle cx={home.x} cy={home.y} r={home.ring} {...LINES} strokeOpacity="0.5" strokeWidth="1.5" />
      <g {...LABELS} fontSize={layout.fontSize} letterSpacing={layout.letterSpacing}>
        {[...cities, home].map((place) => (
          <text key={place.label} x={place.labelX} y={place.labelY}>
            {place.label}
          </text>
        ))}
      </g>
      {/* 感應範圍：看不見，但滑鼠碰得到，比線和點大才好碰。城市排在所有航線後面（＝疊在上面），才不會被隔壁的線蓋住 */}
      <g fill="none" onPointerOver={replay}>
        {cities.map((city, index) => (
          <path key={city.label} data-route={index} d={city.path} stroke="transparent" strokeWidth="26" strokeLinecap="round" pointerEvents="stroke" />
        ))}
        {cities.map((city, index) => (
          <g key={city.label} pointerEvents="all">
            <circle data-route={index} cx={city.x} cy={city.y} r={layout.hitRadius} />
            <rect data-route={index} {...labelBox(city, layout)} />
          </g>
        ))}
        <g pointerEvents="all">
          <circle data-route={ALL_ROUTES} cx={home.x} cy={home.y} r="32" />
          <rect data-route={ALL_ROUTES} {...labelBox(home, layout)} />
        </g>
      </g>
    </svg>
  );
}
