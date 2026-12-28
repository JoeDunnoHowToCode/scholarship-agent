import type { ReactNode } from "react";
import { Link, NavLink, useLocation } from "react-router";

import { DotGrid } from "@/components/dot-grid";
import { SITE_NAME } from "@/lib/site";
import { cn } from "@/lib/utils";

const LINKS = [
  { to: "/scholarships", label: "獎學金" },
  { to: "/about", label: "關於" },
];

// 訪客看到的外框（ADR-157）：品牌名、導覽、內容、頁尾。
// 這裡不放任何登入入口：登入只給管理員，管理員自己開 /api/auth/login（docs/ui-redesign-plan.md 待決定 2）。
export function VisitorShell({ children }: { children: ReactNode }) {
  // 首頁最上面是深綠的大圖：導覽列疊在大圖上（透明底、米白字），內容自己決定寬度（大圖要滿版）
  const overHero = useLocation().pathname === "/";
  return (
    // isolate 讓點陣（-z-10）畫在頁面底色之上、內容之下；卡片有自己的底色，點不會透到卡片上
    <div className="isolate min-h-screen bg-background text-foreground">
      {/* 點陣固定鋪滿視窗，捲動時不跟著跑 */}
      <DotGrid tone="page" className="fixed inset-0 -z-10 size-full" />
      <header className={overHero ? "absolute inset-x-0 top-0 z-10 text-primary-foreground" : "border-b"}>
        <nav aria-label="主要導覽" className="mx-auto flex h-16 max-w-[1040px] items-center justify-between gap-6 px-6">
          <Link to="/" className="flex h-11 items-center font-heading text-lg font-black whitespace-nowrap">
            Find Scholarship
          </Link>
          <div className="flex gap-6">
            {LINKS.map((link) => (
              <NavLink
                key={link.to}
                to={link.to}
                className={({ isActive }) =>
                  cn("flex h-11 items-center text-[15px] font-bold whitespace-nowrap", !overHero && !isActive && "font-normal text-muted-foreground hover:text-foreground")
                }
              >
                {link.label}
              </NavLink>
            ))}
          </div>
        </nav>
      </header>
      <main className={overHero ? undefined : "mx-auto max-w-[1040px] px-6 py-6"}>{children}</main>
      <ShellFooter />
    </div>
  );
}

// 時間一律換成台灣時間顯示；在這裡說一次，不在每個時間後面重複（docs/ui-review-2.md A4）
export function ShellFooter() {
  return (
    <footer className="mx-auto max-w-[1040px] px-6 pb-8 text-xs text-muted-foreground">
      {SITE_NAME} · 頁面上的時間都是台灣時間。
    </footer>
  );
}
