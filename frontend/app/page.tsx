"use client";
import { useCallback, useEffect, useState } from "react";
import { AuthScreen } from "@/components/AuthScreen";
import { Workspace } from "@/components/Workspace";
import { Spinner } from "@/components/bits";
import { ApiError, endpoints } from "@/lib/api";
import type { TokenOut, User } from "@/lib/types";

const TOKEN_KEY = "tg.token";

export default function Home() {
  const [state, setState] = useState<"loading" | "out" | "in">("loading");
  const [token, setToken] = useState<string | null>(null);
  const [user, setUser] = useState<User | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const logout = useCallback((message?: string) => {
    localStorage.removeItem(TOKEN_KEY);
    setToken(null);
    setUser(null);
    setNotice(message ?? null);
    setState("out");
  }, []);

  useEffect(() => {
    const saved = localStorage.getItem(TOKEN_KEY);
    if (!saved) { setState("out"); return; }
    endpoints.me(saved)
      .then((u) => { setToken(saved); setUser(u); setState("in"); })
      .catch((e) => logout(e instanceof ApiError && e.status === 401 ? "Your session expired. Please sign in again." : undefined));
  }, [logout]);

  function onAuthed(t: TokenOut) {
    localStorage.setItem(TOKEN_KEY, t.access_token);
    setToken(t.access_token);
    setUser(t.user);
    setNotice(null);
    setState("in");
  }

  if (state === "loading") return <div className="center-screen"><Spinner label="Loading" /></div>;
  if (state === "out" || !token || !user) {
    return (
      <>
        {notice && <div className="banner">{notice}</div>}
        <AuthScreen onAuthed={onAuthed} />
      </>
    );
  }
  return <Workspace token={token} user={user} onUser={setUser}
    onLogout={() => logout()} onExpired={() => logout("Your session expired. Please sign in again.")} />;
}
