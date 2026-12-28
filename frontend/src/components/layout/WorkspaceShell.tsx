import { Menu } from "@base-ui/react/menu";
import { Bell, CalendarDays, CircleUserRound, GraduationCap, MessageCircleQuestion, type LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import { Link, useLocation } from "react-router";

import { ShellFooter } from "@/components/layout/VisitorShell";
import { useIsPhone } from "@/lib/use-is-phone";

// 工作台的主要頁面（ADR-157）。isCurrent 判斷「現在是不是在這一頁」：獎學金包含列表與每一筆的詳細頁
const MAIN_LINKS: { to: string; label: string; icon: LucideIcon; isCurrent: (pathname: string) => boolean }[] = [
  { to: "/today", label: "今天", icon: CalendarDays, isCurrent: (pathname) => pathname === "/today" },
  { to: "/scholarships", label: "獎學金", icon: GraduationCap, isCurrent: (pathname) => pathname.startsWith("/scholarships") },
  { to: "/ask", label: "問答", icon: MessageCircleQuestion, isCurrent: (pathname) => pathname.startsWith("/ask") },
  { to: "/notifications", label: "通知", icon: Bell, isCurrent: (pathname) => pathname.startsWith("/notifications") },
];
// 不常用的頁面收在右上角的帳號選單
const ACCOUNT_LINKS = [
  { to: "/profile", label: "個人資料" },
  { to: "/settings", label: "設定" },
  { to: "/logs", label: "紀錄" },
];

const menuItemClass = "block rounded-md px-3 py-2.5 outline-none select-none data-[highlighted]:bg-accent data-[highlighted]:text-accent-foreground";

function AccountMenu({ showLogout, onLogout }: { showLogout: boolean; onLogout: () => void }) {
  return (
    <Menu.Root>
      {/* 只有圖示的按鈕要有 aria-label，螢幕閱讀器才唸得出來 */}
      <Menu.Trigger
        aria-label="帳號選單"
        className="flex size-11 cursor-pointer items-center justify-center rounded-full outline-none hover:bg-primary-foreground/10 focus-visible:ring-2 focus-visible:ring-route"
      >
        <CircleUserRound className="size-6" aria-hidden="true" />
      </Menu.Trigger>
      <Menu.Portal>
        <Menu.Positioner sideOffset={8} align="end" className="z-50 outline-none">
          <Menu.Popup className="min-w-40 rounded-xl bg-popover p-1 text-sm text-popover-foreground shadow-md ring-1 ring-foreground/10 outline-none">
            {ACCOUNT_LINKS.map((link) => (
              <Menu.LinkItem key={link.to} closeOnClick render={<Link to={link.to} />} className={menuItemClass}>
                {link.label}
              </Menu.LinkItem>
            ))}
            {/* 本機單人模式（local_owner）沒有登入這件事，所以也沒有登出 */}
            {showLogout && (
              <Menu.Item closeOnClick onClick={onLogout} className={`${menuItemClass} mt-1 w-full cursor-pointer border-t border-border text-left text-destructive`}>
                登出
              </Menu.Item>
            )}
          </Menu.Popup>
        </Menu.Positioner>
      </Menu.Portal>
    </Menu.Root>
  );
}

// 管理員登入後的外框（ADR-157）：深綠的頂端列、帳號選單、內容、頁尾。
// 主要導覽在桌機放頂端；手機放底部（拇指按得到），兩者只會畫出其中一個
export function WorkspaceShell({ showLogout, onLogout, children }: { showLogout: boolean; onLogout: () => void; children: ReactNode }) {
  const { pathname } = useLocation();
  const isPhone = useIsPhone();
  return (
    <div className="min-h-screen bg-background text-foreground">
      <header className="bg-primary text-primary-foreground">
        <div className="mx-auto flex h-16 max-w-[1040px] items-center gap-6 px-6">
          <Link to="/" className="flex h-11 items-center font-heading text-lg font-black whitespace-nowrap">
            Find Scholarship
          </Link>
          {!isPhone && (
            <nav aria-label="主要導覽" className="flex h-full items-stretch gap-6">
              {MAIN_LINKS.map((link) => {
                const current = link.isCurrent(pathname);
                return (
                  <Link
                    key={link.to}
                    to={link.to}
                    aria-current={current ? "page" : undefined}
                    // 目前頁：粗體加亮橘底線（MASTER.md 第 5 節）；其他頁的底線是透明的，字才不會上下跳
                    className={`flex items-center border-b-2 text-sm whitespace-nowrap ${current ? "border-route font-bold" : "border-transparent text-primary-foreground/80 hover:text-primary-foreground"}`}
                  >
                    {link.label}
                  </Link>
                );
              })}
            </nav>
          )}
          <div className="ml-auto">
            <AccountMenu showLogout={showLogout} onLogout={onLogout} />
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-[1040px] px-6 py-6">{children}</main>
      <ShellFooter />
      {isPhone && (
        <>
          {/* 底部分頁固定在畫面上，會蓋住它後面的東西；這一塊空白和它一樣高（64px 加上邊的 1px 線），頁面最後的內容才不會被蓋住 */}
          <div className="h-[calc(4rem+1px)]" aria-hidden="true" />
          <nav aria-label="底部分頁" className="fixed inset-x-0 bottom-0 z-40 grid grid-cols-4 border-t bg-card">
            {MAIN_LINKS.map((link) => {
              const current = link.isCurrent(pathname);
              return (
                <Link
                  key={link.to}
                  to={link.to}
                  aria-current={current ? "page" : undefined}
                  // 目前頁：重點色加粗體（不只靠顏色分辨）
                  className={`flex h-16 flex-col items-center justify-center gap-1 text-xs ${current ? "font-bold text-highlight" : "text-muted-foreground"}`}
                >
                  <link.icon className="size-5" aria-hidden="true" />
                  {link.label}
                </Link>
              );
            })}
          </nav>
        </>
      )}
    </div>
  );
}
