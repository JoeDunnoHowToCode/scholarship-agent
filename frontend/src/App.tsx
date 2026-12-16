import { useEffect } from "react";
import { Navigate, Route, Routes, useLocation, useNavigationType } from "react-router";

import { VisitorShell } from "@/components/layout/VisitorShell";
import { WorkspaceShell } from "@/components/layout/WorkspaceShell";
import { NotFound } from "@/components/not-found";
import { PageSkeleton } from "@/components/page-skeleton";
import { useAuth } from "@/lib/auth";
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

export default function App() {
  const auth = useAuth();
  // 網址「?」後面的篩選條件。管理員開 / 到「今天」；但舊書籤有帶條件（例如 /?open=1）時要轉到列表頁，條件才不會失效
  const { search } = useLocation();
  const routes = (
    <Routes>
      <Route path="/" element={auth.isAdmin ? <Navigate to={search ? { pathname: "/scholarships", search } : "/today"} replace /> : <Home />} />
      <Route path="/scholarships" element={<ScholarshipList />} />
      <Route path="/scholarships/:id" element={<ScholarshipDetail />} />
      <Route path="/about" element={<About />} />
      {/* 工作台的路由只在管理員登入後才存在（ADR-154）：沒登入的人開這些網址會落到最後的「找不到頁面」，
          頁面不會被畫出來，也就不會呼叫受保護的 API */}
      {auth.isAdmin && (
        <>
          <Route path="/today" element={<Today />} />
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
