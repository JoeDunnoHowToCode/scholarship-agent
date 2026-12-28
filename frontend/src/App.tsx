import { useEffect, type ReactNode } from "react";
import { Navigate, Route, Routes, useLocation, useNavigationType } from "react-router";

import { VisitorShell } from "@/components/layout/VisitorShell";
import { WorkspaceShell } from "@/components/layout/WorkspaceShell";
import { NotFound } from "@/components/not-found";
import { PageSkeleton } from "@/components/page-skeleton";
import { useAuth } from "@/lib/auth";
import { siteTitle } from "@/lib/site";
import About from "@/pages/About";
import Ask from "@/pages/Ask";
import Home from "@/pages/Home";
import Logs from "@/pages/Logs";
import Notifications from "@/pages/Notifications";
import Profile from "@/pages/Profile";
import ScholarshipDetail from "@/pages/ScholarshipDetail";
import ScholarshipList from "@/pages/ScholarshipList";
import SettingsPage from "@/pages/Settings";
import Today from "@/pages/Today";

// 換頁時捲到頁首（UI 計畫 A3）；按上一頁、下一頁（POP）時不動，讓瀏覽器回到原本的位置
function ScrollToTop() {
  const { pathname } = useLocation();
  const navigationType = useNavigationType();
  useEffect(() => {
    if (navigationType !== "POP") window.scrollTo(0, 0);
  }, [pathname, navigationType]);
  return null;
}

// 分頁標題由 siteTitle() 統一產生（首頁顯示完整標題，其他頁顯示「<頁面名稱> · 站名」）。React 19 會把元件裡的 <title> 搬到 <head>，
// 而且會沿用 index.html 原本那個，不會多出第二個；換頁時舊的拿掉、新的放上
function Titled({ name, children }: { name?: string; children: ReactNode }) {
  return (
    <>
      <title>{siteTitle(name)}</title>
      {children}
    </>
  );
}

export default function App() {
  const auth = useAuth();
  // 網址「?」後面的篩選條件。管理員開 / 到「今天」；但舊書籤有帶條件（例如 /?open=1）時要轉到列表頁，條件才不會失效
  const { search } = useLocation();
  const routes = (
    <Routes>
      <Route path="/" element={auth.isAdmin ? <Navigate to={search ? { pathname: "/scholarships", search } : "/today"} replace /> : <Titled><Home /></Titled>} />
      <Route path="/scholarships" element={<Titled name="獎學金"><ScholarshipList /></Titled>} />
      {/* 詳細頁的標題要用獎學金名稱，寫在 ScholarshipDetail 裡 */}
      <Route path="/scholarships/:id" element={<ScholarshipDetail />} />
      <Route path="/about" element={<Titled name="關於"><About /></Titled>} />
      {/* 工作台的路由只在管理員登入後才存在（ADR-154）：沒登入的人開這些網址會落到最後的「找不到頁面」，
          頁面不會被畫出來，也就不會呼叫受保護的 API */}
      {auth.isAdmin && (
        <>
          <Route path="/today" element={<Titled name="今天"><Today /></Titled>} />
          <Route path="/ask" element={<Titled name="問答"><Ask /></Titled>} />
          <Route path="/profile" element={<Titled name="個人資料"><Profile /></Titled>} />
          <Route path="/notifications" element={<Titled name="通知"><Notifications /></Titled>} />
          <Route path="/logs" element={<Titled name="紀錄"><Logs /></Titled>} />
          <Route path="/settings" element={<Titled name="設定"><SettingsPage /></Titled>} />
        </>
      )}
      <Route path="*" element={<Titled name="找不到這個頁面"><NotFound /></Titled>} />
    </Routes>
  );

  // 還不知道是訪客還是管理員時，只顯示載入畫面：先畫訪客的導覽再換成工作台，畫面會閃一下
  if (auth.isLoading) {
    return (
      <Titled>
        <div className="min-h-screen bg-background">
          <div className="mx-auto max-w-[1040px] px-6 py-6">
            <PageSkeleton />
          </div>
        </div>
      </Titled>
    );
  }

  // 訪客與管理員各用自己的外框（ADR-157）
  if (!auth.isAdmin) {
    return (
      <VisitorShell>
        <ScrollToTop />
        {routes}
      </VisitorShell>
    );
  }
  return (
    <WorkspaceShell showLogout={auth.authMode === "google"} onLogout={auth.logout}>
      <ScrollToTop />
      {routes}
    </WorkspaceShell>
  );
}
