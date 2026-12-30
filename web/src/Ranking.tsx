import { useState } from "react";
import type { Route, Sort } from "./api";
import { delayText, percent } from "./format";
import { useApi } from "./useApi";

const FIRST = 12;

export function Ranking({ current, onChoose }: { current: string | null; onChoose: (id: string) => void }) {
  const [sort, setSort] = useState<Sort>("late"), [all, setAll] = useState(false);
  const { data, error, reload } = useApi<Route[]>(`routes?sort=${sort}`);
  return (
    <section className="below" id="ranking">
      <h2>Which routes run late most often</h2>
      <p className="lead">Each bar splits the stops a route has made into early, on time and late. On time means up to 1 minute early or 5 minutes late. Both directions are counted together, over the last 7 days with data.</p>
      <div className="tools">
        <label>Sort by{" "}
          <select value={sort} onChange={(event) => setSort(event.target.value as Sort)}>
            <option value="late">Most often late</option><option value="on_time">Most often on time</option>
            <option value="early">Most often early</option><option value="average">Longest average delay</option>
          </select>
        </label>
        <div className="legend"><span><i className="early" />Early</span><span><i className="on" />On time</span><span><i className="late" />Late</span></div>
      </div>
      {error && <p className="notice" role="alert">{error} <button onClick={() => void reload()}>Try again</button></p>}
      {data?.length === 0 && <p className="notice">No route has 20 trips recorded yet. The ranking is updated every morning at 5:00.</p>}
      <table hidden={!data?.length}>
        <thead><tr><th>Route</th><th>Between</th><th>Stops made</th><th className="n">Late</th><th className="n">Average delay</th><th className="n trips">Trips</th></tr></thead>
        <tbody>
          {(all ? data : data?.slice(0, FIRST))?.map((route) => (
            <tr key={route.route_id} className={route.route_id === current ? "current" : ""} onClick={() => onChoose(route.route_id)}>
              <td><button className="plate" aria-label={`Open route ${route.name}`}>{route.name}</button></td>
              <td>{route.between}</td>
              <td>
                <div className="bar" role="img" aria-label={`${percent(route.early_pct)} early, ${percent(route.on_time_pct)} on time, ${percent(route.late_pct)} late`}>
                  {([["early", route.early_pct], ["on", route.on_time_pct], ["late", route.late_pct]] as const)
                    .filter(([, share]) => share > 0).map(([kind, share]) => <i key={kind} className={kind} style={{ flexGrow: share }} />)}
                </div>
              </td>
              <td className="n"><strong>{percent(route.late_pct)}</strong></td>
              <td className="n">{delayText(route.average_delay_s)}</td>
              <td className="n trips">{route.trips}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {data && data.length > FIRST && <button className="more" onClick={() => setAll(!all)}>{all ? `Show the first ${FIRST}` : `Show all ${data.length} routes`}</button>}
    </section>
  );
}
