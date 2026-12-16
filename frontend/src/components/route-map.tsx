// 訪客首頁的航線大圖（MASTER.md 第 8 節）：從台北飛向歐洲幾個城市的航線。
// 純裝飾，所以 aria-hidden（螢幕閱讀器會略過）。寬螢幕與手機各一張構圖，用 640px 斷點切換顯示哪一張。
// 顏色用樣式變數：--primary-foreground 是米白、--route 是亮橘；大圖在淺色與深色模式下相同。

const LINES = { fill: "none", stroke: "var(--primary-foreground)" } as const;
const LABELS = { fill: "var(--primary-foreground)", fontFamily: "var(--font-mono)", fontWeight: 500 } as const;

export function RouteMap() {
  return (
    <>
      {/* 寬螢幕：橫式 */}
      <svg aria-hidden="true" viewBox="0 0 1200 640" preserveAspectRatio="xMidYMid slice" className="absolute inset-0 hidden size-full sm:block">
        {/* 淡色的經緯線 */}
        <g {...LINES} strokeOpacity="0.1" strokeWidth="1">
          <ellipse cx="600" cy="760" rx="980" ry="620" />
          <ellipse cx="600" cy="760" rx="820" ry="500" />
          <ellipse cx="600" cy="760" rx="660" ry="380" />
          <path d="M600 0V640M300 0L420 640M900 0L780 640M40 0L250 640M1160 0L950 640" />
        </g>
        {/* 三條虛線航線：阿姆斯特丹、柏林、斯德哥爾摩 */}
        <g {...LINES} strokeOpacity="0.5" strokeWidth="2" strokeLinecap="round" strokeDasharray="1 9">
          <path d="M1090 520Q760 70 450 145" />
          <path d="M1090 520Q840 90 560 130" />
          <path d="M1090 520Q900 20 640 78" />
        </g>
        {/* 主航線：台北到巴黎。pathLength=1 讓「畫出來」的動畫不用知道線有多長（見 index.css 的 .route-line） */}
        <path className="route-line" pathLength="1" d="M1090 520Q700 110 330 205" fill="none" stroke="var(--route)" strokeWidth="2.5" strokeLinecap="round" />
        <g fill="var(--primary-foreground)">
          <circle cx="450" cy="145" r="5" />
          <circle cx="560" cy="130" r="5" />
          <circle cx="640" cy="78" r="5" />
          <circle cx="1090" cy="520" r="7" />
        </g>
        <circle cx="330" cy="205" r="7" fill="var(--route)" />
        <circle cx="1090" cy="520" r="16" {...LINES} strokeOpacity="0.5" strokeWidth="1.5" />
        <g {...LABELS} fontSize="13" letterSpacing="1.5">
          <text x="296" y="186">PARIS</text>
          <text x="412" y="127">AMSTERDAM</text>
          <text x="574" y="118">BERLIN</text>
          <text x="656" y="70">STOCKHOLM</text>
          <text x="1040" y="562">TAIPEI</text>
        </g>
      </svg>
      {/* 手機：直式，五個城市都在畫面上半部，下半部留給標題 */}
      <svg aria-hidden="true" viewBox="0 0 390 656" preserveAspectRatio="xMidYMin slice" className="absolute inset-0 size-full sm:hidden">
        <g {...LINES} strokeOpacity="0.1" strokeWidth="1">
          <ellipse cx="195" cy="700" rx="520" ry="640" />
          <ellipse cx="195" cy="700" rx="400" ry="520" />
          <ellipse cx="195" cy="700" rx="280" ry="400" />
          <path d="M195 0V656M70 0L120 656M320 0L270 656" />
        </g>
        <g {...LINES} strokeOpacity="0.5" strokeWidth="2" strokeLinecap="round" strokeDasharray="1 8">
          <path d="M338 286Q250 70 120 150" />
          <path d="M338 286Q290 130 196 140" />
          <path d="M338 286Q330 150 270 112" />
        </g>
        <path className="route-line" pathLength="1" d="M338 286Q170 120 56 196" fill="none" stroke="var(--route)" strokeWidth="2.5" strokeLinecap="round" />
        <g fill="var(--primary-foreground)">
          <circle cx="120" cy="150" r="4.5" />
          <circle cx="196" cy="140" r="4.5" />
          <circle cx="270" cy="112" r="4.5" />
          <circle cx="338" cy="286" r="6.5" />
        </g>
        <circle cx="56" cy="196" r="6.5" fill="var(--route)" />
        <circle cx="338" cy="286" r="15" {...LINES} strokeOpacity="0.5" strokeWidth="1.5" />
        <g {...LABELS} fontSize="12" letterSpacing="1.2">
          <text x="34" y="222">PARIS</text>
          <text x="56" y="136">AMSTERDAM</text>
          <text x="186" y="126">BERLIN</text>
          <text x="282" y="106">STOCKHOLM</text>
          <text x="254" y="290">TAIPEI</text>
        </g>
      </svg>
    </>
  );
}
