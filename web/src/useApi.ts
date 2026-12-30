import { useCallback, useEffect, useRef, useState } from "react";
import { call, messageOf } from "./api";

/** Loads a path, and again every `seconds` while the page is visible. The last good answer stays on screen. */
export function useApi<T>(path: string | null, seconds = 0) {
  const [state, setState] = useState<{ path: string | null; data: T | null; error: string | null }>({ path: null, data: null, error: null });
  const latest = useRef(0);
  const load = useCallback(async () => {
    if (path === null) return;
    const mine = ++latest.current;
    try {
      const data = await call<T>(path);
      if (mine === latest.current) setState({ path, data, error: null });
    } catch (error) {
      if (mine === latest.current) setState((old) => ({ path, data: old.path === path ? old.data : null, error: messageOf(error) }));
    }
  }, [path]);
  useEffect(() => {
    void load();
    const requests = latest;
    if (!seconds) return () => { requests.current++; };
    const timer = setInterval(() => { if (!document.hidden) void load(); }, seconds * 1000);
    const back = () => { if (!document.hidden) void load(); };
    document.addEventListener("visibilitychange", back);
    return () => { requests.current++; clearInterval(timer); document.removeEventListener("visibilitychange", back); };
  }, [load, seconds]);
  const current = state.path === path;
  return { data: current ? state.data : null, error: current ? state.error : null, reload: load };
}
