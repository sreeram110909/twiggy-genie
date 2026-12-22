import "./styles/global.css";
import { Workspace } from "./features/Workspace";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Navigate, useLocation } from "react-router";
import {
  QueryClient,
  QueryClientProvider,
  useQuery,
} from "@tanstack/react-query";
import { useEffect } from "react";
import { Access } from "./features/Access";
import { api, ApiError, bindSession } from "./api/client";
import type { Session } from "./api/contracts";

const cache = new QueryClient({
  defaultOptions: {
    queries: { retry: false, refetchOnWindowFocus: false },
    mutations: { retry: false },
  },
});
function App() {
  const { pathname } = useLocation();
  const session = useQuery({
    queryKey: ["session"],
    queryFn: async () => {
      try {
        const data = await api<Session>("/session");
        bindSession(data.session_marker);
        return { ...data, offset: Date.parse(data.server_time) - Date.now() };
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) return null;
        throw e;
      }
    },
  });
  useEffect(() => {
    function end(event?: Event) {
      bindSession("");
      cache.clear();
      window.location.replace(event?.type === "signed-out" ? "/" : "/?ended");
    }
    function renew() {
      void session.refetch();
    }
    window.addEventListener("session-ended", end);
    window.addEventListener("signed-out", end);
    window.addEventListener("focus", renew);
    const s = session.data;
    const next = s?.next_eligible_at
      ? setTimeout(
          renew,
          Math.max(
            1000,
            Date.parse(s.next_eligible_at) - Date.now() - s.offset + 100,
          ),
        )
      : undefined;
    const restored = (event: PageTransitionEvent) => {
      if (event.persisted) window.location.reload();
    };
    window.addEventListener("pageshow", restored);
    const timer = s
      ? setTimeout(
          end,
          Math.max(0, Date.parse(s.expires_at) - Date.now() - s.offset),
        )
      : undefined;
    return () => {
      window.removeEventListener("session-ended", end);
      window.removeEventListener("signed-out", end);
      window.removeEventListener("focus", renew);
      clearTimeout(timer);
      clearTimeout(next);
      window.removeEventListener("pageshow", restored);
    };
  }, [session.data]);
  if (session.isPending)
    return <div className="center">Opening Twiggy Genie…</div>;
  if (session.isError)
    return (
      <div className="center">
        <button className="button" onClick={() => session.refetch()}>
          Reconnect
        </button>
      </div>
    );
  const refresh = async () => {
    await session.refetch({ throwOnError: true });
  };
  const access = ["/", "/try", "/login", "/signup"].includes(pathname);
  if (!session.data)
    return access ? (
      <Access key={pathname} page={pathname} refresh={refresh} />
    ) : (
      <Navigate to="/" replace />
    );
  return access ? (
    <Navigate to="/genie" replace />
  ) : (
    <Workspace key={session.data.session_marker} session={session.data} />
  );
}
createRoot(document.getElementById("root")!).render(
  <QueryClientProvider client={cache}>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </QueryClientProvider>,
);
