import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { AccountDialog } from "./AccountDialog";
import { ApiError, call, messageOf, routePath, type Line, type Route, type RouteDetail, type RouteName, type Summary, type Vehicles } from "./api";
import { Blind, type Sign } from "./Blind";
import { BusMap } from "./BusMap";
import { delayText, percent, period, timeOf } from "./format";
import { Ranking } from "./Ranking";
import { RouteSection } from "./RouteSection";
import { Trust } from "./Trust";
import { useApi } from "./useApi";

const NO_LINES: Line[] = [], NO_VEHICLES: Vehicles["vehicles"] = [];
/** Only a hint, so visitors without an account do not cause a refused request. The session is in the cookie. */
const SIGNED_IN = "signed-in";
const fromAddress = () => new URLSearchParams(location.search).get("route");

export function App() {
  const [routeId, setRouteId] = useState(fromAddress);
  const summary = useApi<Summary>("summary", 60), live = useApi<Vehicles>("vehicles", 30), lines = useApi<Line[]>("lines");
  const ranking = useApi<Route[]>("routes?sort=late");
  const chosen = routeId ?? ranking.data?.[0]?.route_id ?? null;
  const detail = useApi<RouteDetail>(chosen && routePath(chosen));
  const section = useRef<HTMLElement>(null), scroll = useRef(false);

  const choose = useCallback((id: string, show = false) => {
    if (id !== fromAddress()) history.pushState(null, "", `?route=${encodeURIComponent(id)}`);
    setRouteId(id);
    if (show) { scroll.current = true; section.current?.scrollIntoView(); section.current?.focus({ preventScroll: true }); }
  }, []);
  useEffect(() => {
    const back = () => setRouteId(fromAddress());
    addEventListener("popstate", back);
    return () => removeEventListener("popstate", back);
  }, []);
  // The section changes height once the route arrives, so go to it again.
  useEffect(() => { if (scroll.current && detail.data) { scroll.current = false; section.current?.scrollIntoView(); } }, [detail.data]);

  // The blind keeps the last route while the next one loads.
  const [last, setLast] = useState<RouteDetail | null>(null);
  useEffect(() => { if (detail.data) setLast(detail.data); }, [detail.data]);
  const shown = detail.data ?? last;
  const sign: Sign | null = shown && { id: shown.route_id, name: shown.name, text: shown.directions[0]?.towards ?? shown.between ?? "" };

  // ---------- search
  const [query, setQuery] = useState(""), [found, setFound] = useState<RouteName[]>([]), [missing, setMissing] = useState<string | null>(null);
  useEffect(() => {
    const text = query.trim();
    if (!text) { setFound([]); return; }
    let current = true;
    const timer = setTimeout(() => { call<RouteName[]>(`search?q=${encodeURIComponent(text)}`).then((list) => current && setFound(list), () => {}); }, 250);
    return () => { current = false; clearTimeout(timer); };
  }, [query]);
  const search = async (event: FormEvent) => {
    event.preventDefault();
    const text = query.trim();
    if (!text) return;
    try {
      const [best] = await call<RouteName[]>(`search?q=${encodeURIComponent(text)}`);
      if (best) choose(best.route_id);
      setMissing(best ? null : `No bus route matches "${text}". Try a number like 39A, or a place like Ongar.`);
    } catch (error) { setMissing(messageOf(error)); }
  };
  useEffect(() => setMissing(null), [chosen]);

  // ---------- account
  const [email, setEmail] = useState<string | null>(null), [favourites, setFavourites] = useState<RouteName[]>([]);
  const [open, setOpen] = useState(false), [problem, setProblem] = useState<string | null>(null);
  const refresh = useCallback(async () => {
    try {
      const account = await call<{ email: string }>("account");
      setFavourites(await call<RouteName[]>("favourites"));
      setEmail(account.email);
      localStorage.setItem(SIGNED_IN, "yes");
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) { setEmail(null); setFavourites([]); localStorage.removeItem(SIGNED_IN); } else throw error;
    }
  }, []);
  useEffect(() => { if (localStorage.getItem(SIGNED_IN)) refresh().catch(() => {}); }, [refresh]);
  const saved = favourites.some((route) => route.route_id === chosen);
  const save = async () => {
    if (!email) { setOpen(true); return; }
    setProblem(null);
    try {
      await call(`favourites/${encodeURIComponent(chosen!)}`, saved ? "DELETE" : "PUT");
      await refresh();
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) { setEmail(null); setOpen(true); } else setProblem(messageOf(error));
    }
  };

  const total = summary.data, count = live.data?.vehicles.length ?? 0;
  const problemText = missing ?? detail.error;
  const verdict = problemText ?? (!shown ? "Loading the routes" : shown.ranking
    ? `Late at ${percent(shown.ranking.late_pct)} of its stops. On average, ${delayText(shown.ranking.average_delay_s)}.`
    : "Not enough trips recorded yet to judge this route.");
  const status = live.data?.updated_at ? `${count ? "Live, updated" : "Paused, last update"} at ${timeOf(live.data.updated_at)}` : live.error ?? "Loading live positions";

  return (
    <>
      <header className="hero">
        <BusMap lines={lines.data ?? NO_LINES} vehicles={live.data?.vehicles ?? NO_VEHICLES} route={chosen} />
        <div className="top">
          <strong>Ireland Bus Delays</strong><span role="status">{status}</span>
          <button onClick={() => setOpen(true)}>{email ? "Your account" : "Sign in"}</button>
        </div>
        <div className="ask">
          <h1>Is your bus running late?</h1>
          <p>
            {count > 0 && `${count.toLocaleString("en-IE")} buses are on the map right now. `}
            {live.data && count === 0 && "No live positions in the last 10 minutes. The ranking below still works. "}
            {total?.late_pct != null && total.first_day && total.last_day && `${percent(total.late_pct)} of the stops recorded ${period(total.first_day, total.last_day)} were reached more than 5 minutes late.`}
          </p>
          <div className="blind">
            <Blind sign={sign} />
            <div className="verdict">
              <p aria-live="polite">{verdict}</p>
              {shown && !problemText && <button onClick={() => choose(shown.route_id, true)}>See the route</button>}
            </div>
          </div>
          <form className="search" role="search" onSubmit={(event) => void search(event)}>
            <label className="sr" htmlFor="q">Route number or place</label>
            <input id="q" list="names" value={query} onChange={(event) => setQuery(event.target.value)} maxLength={60} placeholder="Route number or place, like 39A" autoComplete="off" />
            <datalist id="names">{found.map((route) => <option key={route.route_id} value={route.name}>{route.between}</option>)}</datalist>
            <button>Find</button>
          </form>
        </div>
      </header>
      <main>
        <Ranking current={chosen} onChoose={(id) => choose(id, true)} />
        <div className="route">
          <section className="below" ref={section} tabIndex={-1} aria-label="Route">
            {problem && <p className="notice" role="alert">{problem}</p>}
            {detail.data ? <RouteSection key={detail.data.route_id} route={detail.data} saved={saved} onSave={() => void save()} />
              : <p className="notice">{detail.error ?? (ranking.data?.length === 0 && !chosen ? "Search for a route to see its delays." : "Loading the route")}</p>}
          </section>
        </div>
        <Trust summary={total} />
      </main>
      <footer>
        <p>Bus data by the National Transport Authority, <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>. This site is not run by the NTA.</p>
        <p><a href="/docs">Use the data in your project</a></p>
      </footer>
      <AccountDialog open={open} email={email} favourites={favourites} onClose={() => setOpen(false)} onChange={refresh}
        onChoose={(id) => { setOpen(false); choose(id, true); }} />
    </>
  );
}
