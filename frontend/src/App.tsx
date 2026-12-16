import { Menu } from "@base-ui/react/menu";
import { useEffect } from "react";
import { Link, NavLink, Route, Routes, useLocation, useNavigationType } from "react-router";

import { ShellFooter, VisitorShell } from "@/components/layout/VisitorShell";
import { NotFound } from "@/components/not-found";
import { PageSkeleton } from "@/components/page-skeleton";
import { useAuth } from "@/lib/auth";
import Ask from "@/pages/Ask";
import Logs from "@/pages/Logs";
import Notifications from "@/pages/Notifications";
import Profile from "@/pages/Profile";
import ScholarshipDetail from "@/pages/ScholarshipDetail";
import ScholarshipList from "@/pages/ScholarshipList";
import SettingsPage from "@/pages/Settings";

// 導覽列分主要與次要（ADR-106）：登入管理員顯示完整功能；未登入公開訪客只看得到「獎學金」與登入按鈕（ADR-154）
const ADMIN_LINKS = [
  { to: "/ask", label: "問答" },
  { to: "/notifications", label: "通知" },
];
const MORE_LINKS = [
  { to: "/profile", label: "個人資料" },
  { to: "/logs", label: "紀錄" },
  { to: "/settings", label: "設定" },
];

const linkClass = (active: boolean) =>
  active ? "text-sm font-medium whitespace-nowrap" : "text-sm whitespace-nowrap text-muted-foreground hover:text-foreground";

// 換頁時捲到頁首（UI 計畫 A3）；按上一頁、下一頁（POP）時不動，讓瀏覽器回到原本的位置
function ScrollToTop() {
  const { pathname } = useLocation();
  const navigationType = useNavigationType();
  useEffect(() => {
    if (navigationType !== "POP") window.scrollTo(0, 0);
  }, [pathname, navigationType]);
  return null;
}

function MoreMenu({
  authMode,
  onLogout,
}: {
  authMode: "google" | "local_owner";
  onLogout: () => void;
}) {
  const { pathname } = useLocation();
  const current = MORE_LINKS.find((link) => pathname.startsWith(link.to));
  return (
    <Menu.Root>
      {/* 在次要頁面時，按鈕直接寫那一頁的名稱，看得出自己在哪裡 */}
      <Menu.Trigger className={`${linkClass(Boolean(current))} flex cursor-pointer items-center gap-1 rounded-sm outline-none focus-visible:ring-2 focus-visible:ring-ring`}>
        {current?.label ?? "更多"} <span aria-hidden>▾</span>
      </Menu.Trigger>
      <Menu.Portal>
        <Menu.Positioner sideOffset={8} align="end" className="z-50 outline-none">
          <Menu.Popup className="min-w-32 rounded-lg bg-popover p-1 text-sm text-popover-foreground shadow-md ring-1 ring-foreground/10 outline-none">
            {MORE_LINKS.map((link) => (
              <Menu.LinkItem
                key={link.to}
                closeOnClick
                render={<Link to={link.to} />}
                className="block rounded-md px-3 py-2 outline-none select-none data-[highlighted]:bg-accent data-[highlighted]:text-accent-foreground"
              >
                {link.label}
              </Menu.LinkItem>
            ))}
            {authMode === "google" && (
              <Menu.Item
                closeOnClick
                onClick={onLogout}
                className="mt-1 block w-full cursor-pointer border-t border-border px-3 py-2 text-left text-destructive outline-none select-none data-[highlighted]:bg-accent"
              >
                登出
              </Menu.Item>
            )}
          </Menu.Popup>
        </Menu.Positioner>
      </Menu.Portal>
    </Menu.Root>
  );
}

export default function App() {
  const auth = useAuth();
  const routes = (
    <Routes>
      <Route path="/" element={<ScholarshipList />} />
      <Route path="/scholarships/:id" element={<ScholarshipDetail />} />
      {/* 工作台的路由只在管理員登入後才存在（ADR-154）：沒登入的人開這些網址會落到最後的「找不到頁面」，
          頁面不會被畫出來，也就不會呼叫受保護的 API */}
      {auth.isAdmin && (
        <>
          <Route path="/ask" element={<Ask />} />
          <Route path="/profile" element={<Profile />} />
          <Route path="/notifications" element={<Notifications />} />
          <Route path="/logs" element={<Logs />} />
          <Route path="/settings" element={<SettingsPage />} />
        </>
      )}
      <Route path="*" element={<NotFound />} />
    </Routes>
  );

  // 還不知道是訪客還是管理員時，只顯示載入畫面：先畫訪客的導覽再換成工作台，畫面會閃一下
  if (auth.isLoading) {
    return (
      <div className="min-h-screen bg-background">
        <div className="mx-auto max-w-[1040px] px-6 py-6">
          <PageSkeleton />
        </div>
      </div>
    );
  }

  // 訪客用訪客的外框（ADR-157）；管理員暫時沿用下面原本的導覽列
  if (!auth.isAdmin) {
    return (
      <VisitorShell>
        <ScrollToTop />
        {routes}
      </VisitorShell>
    );
  }

  return (
    <div className="min-h-screen bg-background text-foreground">
      <ScrollToTop />
      <header className="border-b">
        <nav className="mx-auto flex max-w-5xl items-center gap-5 px-4 py-3 sm:gap-6">
          {/* 品牌名稱回首頁（UI 計畫 D5）；手機上不顯示，和「獎學金」連到同一頁，把位置留給連結 */}
          <NavLink to="/" className="hidden font-semibold whitespace-nowrap sm:inline">
            留學獎學金
          </NavLink>
          <NavLink to="/" end className={({ isActive }) => linkClass(isActive)}>
            獎學金
          </NavLink>
          {auth.isAdmin &&
            ADMIN_LINKS.map((link) => (
              <NavLink key={link.to} to={link.to} className={({ isActive }) => linkClass(isActive)}>
                {link.label}
              </NavLink>
            ))}
          <div className="ml-auto">{auth.isAdmin && <MoreMenu authMode={auth.authMode} onLogout={auth.logout} />}</div>
        </nav>
      </header>
      <main className="mx-auto max-w-5xl px-4 py-6">{routes}</main>
      <ShellFooter />
    </div>
  );
}
