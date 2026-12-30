import { useState } from "react";
import type { RouteDetail } from "./api";
import { HourChart, StopChart } from "./charts";

interface Props { route: RouteDetail; saved: boolean; onSave: () => void }

export function RouteSection({ route, saved, onSave }: Props) {
  const [chosen, setChosen] = useState(0);
  const direction = route.directions[chosen] ?? route.directions[0];
  return (
    <>
      <div className="route-head">
        <span className="plate">{route.name}</span>
        <div>
          <h2>{direction?.towards ?? route.between}</h2>
          <p>{route.between}. {route.ranking ? `${route.ranking.trips} trips recorded in the last 7 days with data.` : "Fewer than 20 trips recorded, so it is not in the ranking yet."}</p>
        </div>
        <button className="save" aria-pressed={saved} onClick={onSave}>{saved ? "Saved" : "Save route"}</button>
      </div>
      {!direction && <p className="notice">No bus on this route has reported a delay in the last 7 days with data. Most Bus Éireann routes outside Waterford city share only the position of the bus.</p>}
      {direction && (
        <>
          <h3>Where the delay builds up</h3>
          <p>Average delay at each stop towards {direction.towards}. Point at a stop to see its name.</p>
          {route.directions.length > 1 && (
            <div className="switch" role="group" aria-label="Direction">
              {route.directions.map((item, i) => <button key={item.direction_id} aria-pressed={item === direction} onClick={() => setChosen(i)}>Towards {item.towards}</button>)}
            </div>
          )}
          <StopChart stops={direction.stops} />
          {route.hours.length > 0 && (
            <>
              <h3>When it runs late</h3>
              <p>Share of stops reached more than 5 minutes late, by planned hour and in both directions. Striped hours have no data.</p>
              <HourChart hours={route.hours} />
            </>
          )}
        </>
      )}
    </>
  );
}
