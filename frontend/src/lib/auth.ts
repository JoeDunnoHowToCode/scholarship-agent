import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap, type Schemas } from "@/api/client";

export type AuthMe = Schemas["AuthMeOut"];

// 管理目前瀏覽器的登入狀態（ADR-154）：預設採 fail-closed，載入中或錯誤時不視為管理員
export function useAuth() {
  const queryClient = useQueryClient();
  const me = useQuery({
    queryKey: ["auth", "me"],
    queryFn: async () => unwrap(await api.GET("/api/auth/me")),
    retry: false,
  });
  const logoutMutation = useMutation({
    mutationFn: async () => unwrap(await api.POST("/api/auth/logout")),
    onSuccess: () => {
      // 登出後清掉所有個人資料／評分等快取，確保切換回公開瀏覽不殘留私密資料
      queryClient.clear();
      void queryClient.invalidateQueries({ queryKey: ["auth", "me"] });
    },
  });

  const authenticated = Boolean(me.data?.authenticated);
  const isAdmin = authenticated && me.data?.user?.role === "admin";
  return {
    isLoading: me.isPending,
    isError: me.isError,
    authenticated,
    isAdmin,
    authMode: me.data?.auth_mode ?? "google",
    user: me.data?.user ?? null,
    isLoggingOut: logoutMutation.isPending,
    logout: () => logoutMutation.mutate(),
  };
}
