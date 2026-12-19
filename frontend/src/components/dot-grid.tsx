// 訪客區背景的點陣（issue #103）：用 canvas 畫一格一格的小圓點。純裝飾，所以 aria-hidden，也不接收滑鼠。
// tone 決定配色：hero 是首頁深綠大圖上的米白點；page 是一般頁面底上的點（跟著淺色、深色變）。
// 顏色一律從 CSS 變數讀（index.css），不寫死色碼。

import { useEffect, useRef } from "react";

// 每格幾 px、點的半徑
const GAP = 26;
const RADIUS = 1.3;
// 平常點的不透明度（0 看不見、1 全不透明）
const ALPHA = { hero: 0.16, page: 0.16 };
// 點的顏色用哪個 CSS 變數
const COLOR = { hero: "--primary-foreground", page: "--foreground" };

type Tone = keyof typeof COLOR;

export function DotGrid({ tone, className }: { tone: Tone; className: string }) {
  const ref = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = ref.current;
    // 測試用的假頁面（jsdom）沒有 ResizeObserver 也不會畫圖，就不畫
    if (!canvas || typeof ResizeObserver === "undefined") return;
    const context = canvas.getContext("2d");
    if (!context) return;

    // 畫出所有的點。高解析度螢幕（devicePixelRatio 2）時畫布的實際像素加倍，點才不會糊
    const draw = () => {
      const ratio = window.devicePixelRatio || 1;
      const { width, height } = canvas.getBoundingClientRect();
      canvas.width = Math.round(width * ratio);
      canvas.height = Math.round(height * ratio);
      context.setTransform(ratio, 0, 0, ratio, 0, 0);
      context.fillStyle = getComputedStyle(canvas).getPropertyValue(COLOR[tone]);
      context.globalAlpha = ALPHA[tone];
      context.beginPath();
      for (let y = GAP / 2; y < height; y += GAP) {
        for (let x = GAP / 2; x < width; x += GAP) {
          context.moveTo(x + RADIUS, y);
          context.arc(x, y, RADIUS, 0, Math.PI * 2);
        }
      }
      context.fill();
    };
    // 畫面大小改變時重鋪
    const resize = new ResizeObserver(draw);
    resize.observe(canvas);
    return () => resize.disconnect();
  }, [tone]);

  return <canvas ref={ref} aria-hidden="true" className={`dot-grid pointer-events-none ${className}`} />;
}
