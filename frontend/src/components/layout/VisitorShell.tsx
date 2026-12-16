import type { ReactNode } from "react";
import { Link, NavLink } from "react-router";

// 訪客看到的外框（ADR-157）：品牌名、導覽、內容、頁尾。
// 這裡不放任何登入入口：登入只給管理員，管理員自己開 /api/auth/login（docs/ui-redesign-plan.md 待決定 2）。
export function VisitorShell({ children }: { children: ReactNode }) {
  return (
    <div className="min-h-screen bg-background text-foreground">
      <header className="border-b">
        <nav aria-label="主要導覽" className="mx-auto flex h-16 max-w-[1040px] items-center gap-6 px-6">
          <Link to="/" className="font-heading text-lg font-black whitespace-nowrap">
            留學獎學金
          </Link>
          <NavLink
            to="/"
            end
            className={({ isActive }) =>
              isActive ? "text-sm font-bold whitespace-nowrap" : "text-sm whitespace-nowrap text-muted-foreground hover:text-foreground"
            }
          >
            獎學金
          </NavLink>
        </nav>
      </header>
      <main className="mx-auto max-w-[1040px] px-6 py-6">{children}</main>
      <ShellFooter />
    </div>
  );
}

// 時間一律換成台灣時間顯示；在這裡說一次，不在每個時間後面重複（docs/ui-review-2.md A4）
export function ShellFooter() {
  return <footer className="mx-auto max-w-[1040px] px-6 pb-8 text-xs text-muted-foreground">頁面上的時間都是台灣時間。</footer>;
}
