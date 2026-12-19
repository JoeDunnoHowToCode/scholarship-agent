// 訪客區背景的點陣（issue #103）：用 canvas 畫一格一格的小圓點。純裝飾，所以 aria-hidden，也不接收滑鼠。
// 滑鼠靠近時附近的點被推開（越近推越遠），同時變大、顏色偏向強調色；滑鼠離開後慢慢回原位。
// tone 決定配色：hero 是首頁深綠大圖上的米白點；page 是一般頁面底上的點（跟著淺色、深色變）。
// 顏色一律從 CSS 變數讀（index.css），不寫死色碼。
// 滑鼠位置在 window 上監聽（畫布自己 pointer-events: none，收不到滑鼠，也不會擋到底下的東西）。

import { useEffect, useRef } from "react";

// 每格幾 px、點的半徑
const GAP = 26;
const RADIUS = 1.3;
// 滑鼠多近（px）的點會被推開、最多推幾 px、每一格畫面往目標靠近幾成
const REACH = 130;
const PUSH = 18;
const EASE = 0.18;
// 手指點一下時，推開的點停多久（毫秒）才放開，讓點慢慢回原位
const TAP_HOLD = 300;
// 每種配色：點的顏色、被推開時偏向的顏色、平常的不透明度、被推到最近時再加多少不透明度
const TONES = {
  hero: { color: "--primary-foreground", accent: "--route", alpha: 0.16, boost: 0.7 },
  page: { color: "--foreground", accent: "--highlight", alpha: 0.16, boost: 0.7 },
};

type Dot = { x: number; y: number; ox: number; oy: number; k: number };

export function DotGrid({ tone, className }: { tone: keyof typeof TONES; className: string }) {
  const ref = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = ref.current;
    // 測試用的假頁面（jsdom）沒有 ResizeObserver 也不會畫圖，就不畫
    if (!canvas || typeof ResizeObserver === "undefined") return;
    const context = canvas.getContext("2d");
    if (!context) return;
    const { alpha, boost } = TONES[tone];

    // dots：每個點的原位（x, y）、目前被推開多少（ox, oy）、靠近程度 k（0 平常，1 滑鼠就在上面）
    let dots: Dot[] = [];
    let colors = { base: "", accent: "" };
    // 滑鼠在視窗裡的位置；不在視窗裡就是 null
    let pointer: { x: number; y: number } | null = null;
    // 動畫迴圈有沒有在跑：沒有東西在動時停下來，不浪費電
    let running = false;
    let handle = 0;

    const readColors = () => {
      const style = getComputedStyle(canvas);
      colors = { base: style.getPropertyValue(TONES[tone].color), accent: style.getPropertyValue(TONES[tone].accent) };
    };

    // 依畫布大小重新鋪點。高解析度螢幕（devicePixelRatio 2）時畫布的實際像素加倍，點才不會糊
    const layout = () => {
      const ratio = window.devicePixelRatio || 1;
      const { width, height } = canvas.getBoundingClientRect();
      canvas.width = Math.round(width * ratio);
      canvas.height = Math.round(height * ratio);
      context.setTransform(ratio, 0, 0, ratio, 0, 0);
      dots = [];
      for (let y = GAP / 2; y < height; y += GAP) {
        for (let x = GAP / 2; x < width; x += GAP) dots.push({ x, y, ox: 0, oy: 0, k: 0 });
      }
    };

    // 畫一格畫面：每個點往目標靠近一點，回傳還有沒有點在動
    const step = () => {
      const box = canvas.getBoundingClientRect();
      // 滑鼠換成畫布上的座標（首頁大圖會跟著捲動，所以每次都重算）
      const px = pointer ? pointer.x - box.left : Infinity;
      const py = pointer ? pointer.y - box.top : Infinity;
      let moving = false;
      context.clearRect(0, 0, box.width, box.height);
      // 平常的點一次畫完；被推開的點顏色不同，另外一個一個畫
      context.globalAlpha = alpha;
      context.fillStyle = colors.base;
      context.beginPath();
      const near: Dot[] = [];
      for (const dot of dots) {
        const dx = dot.x - px;
        const dy = dot.y - py;
        const distance = Math.hypot(dx, dy);
        // 目標：滑鼠範圍內的點往外推，越近推越遠
        let [tx, ty, tk] = [0, 0, 0];
        if (distance < REACH) {
          const force = 1 - distance / REACH;
          tx = (dx / (distance || 1)) * force * force * PUSH;
          ty = (dy / (distance || 1)) * force * force * PUSH;
          tk = force * 0.6;
        }
        // 差很少時直接放到目標上，點才會完全停下來（回到原位時和一開始的畫面一模一樣）
        if (Math.abs(tx - dot.ox) < 0.05 && Math.abs(ty - dot.oy) < 0.05 && Math.abs(tk - dot.k) < 0.005) {
          [dot.ox, dot.oy, dot.k] = [tx, ty, tk];
        } else {
          dot.ox += (tx - dot.ox) * EASE;
          dot.oy += (ty - dot.oy) * EASE;
          dot.k += (tk - dot.k) * EASE;
          moving = true;
        }
        if (dot.k > 0) near.push(dot);
        else {
          context.moveTo(dot.x + dot.ox + RADIUS, dot.y + dot.oy);
          context.arc(dot.x + dot.ox, dot.y + dot.oy, RADIUS, 0, Math.PI * 2);
        }
      }
      context.fill();
      // 被推開的點：變大、變不透明，顏色由原色往強調色混（原色畫 1−k、強調色畫 k）
      for (const dot of near) {
        const shown = alpha + boost * dot.k;
        for (const [color, share] of [[colors.base, 1 - dot.k], [colors.accent, dot.k]] as const) {
          context.globalAlpha = shown * share;
          context.fillStyle = color;
          context.beginPath();
          context.arc(dot.x + dot.ox, dot.y + dot.oy, RADIUS + 1.6 * dot.k, 0, Math.PI * 2);
          context.fill();
        }
      }
      return moving;
    };

    const frame = () => {
      running = step();
      if (running) handle = requestAnimationFrame(frame);
    };
    // 有東西可能要動時呼叫：迴圈沒在跑才啟動，不會同時跑兩個
    const start = () => {
      if (running) return;
      running = true;
      handle = requestAnimationFrame(frame);
    };

    // 系統設定「減少動態效果」的人：只顯示不動的點。每次都重新問，使用者中途改設定也跟得上
    const still = window.matchMedia("(prefers-reduced-motion: reduce)");

    let release = 0;

    // 滑鼠移動：點跟著推開。手指在滑動時是在捲頁面，不跟著推（否則手指離開後點會一直停在推開的樣子）
    const onMove = (event: PointerEvent) => {
      if (still.matches || event.pointerType === "touch") return;
      pointer = { x: event.clientX, y: event.clientY };
      start();
    };
    // 手指點一下：在那裡推開一次，過一下就放開。只讀位置、不呼叫 preventDefault，捲動照常
    const onDown = (event: PointerEvent) => {
      if (still.matches || event.pointerType !== "touch") return;
      pointer = { x: event.clientX, y: event.clientY };
      start();
      clearTimeout(release);
      release = window.setTimeout(() => {
        pointer = null;
        start();
      }, TAP_HOLD);
    };
    // 滑鼠離開視窗（relatedTarget 是 null）：點慢慢回原位
    const onLeave = (event: MouseEvent) => {
      if (event.relatedTarget) return;
      pointer = null;
      start();
    };

    // 畫面大小改變時重鋪
    const resize = new ResizeObserver(() => {
      layout();
      step();
    });
    // 深淺色切換時 main.tsx 會在 <html> 加上或拿掉 .dark：重讀顏色、重畫
    const theme = new MutationObserver(() => {
      readColors();
      step();
    });
    readColors();
    resize.observe(canvas);
    theme.observe(document.documentElement, { attributes: true, attributeFilter: ["class"] });
    // passive：只讀位置，不擋捲動
    window.addEventListener("pointermove", onMove, { passive: true });
    window.addEventListener("pointerdown", onDown, { passive: true });
    window.addEventListener("scroll", start, { passive: true });
    document.addEventListener("mouseout", onLeave);
    return () => {
      resize.disconnect();
      theme.disconnect();
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerdown", onDown);
      clearTimeout(release);
      window.removeEventListener("scroll", start);
      document.removeEventListener("mouseout", onLeave);
      cancelAnimationFrame(handle);
    };
  }, [tone]);

  return <canvas ref={ref} aria-hidden="true" className={`dot-grid pointer-events-none ${className}`} />;
}
