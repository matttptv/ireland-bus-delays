import { useEffect, useRef, useState } from "react";
import type { Line, Vehicle } from "./api";
import { delayText, sentence } from "./format";
import { AREA_NAMES, MapView, type Area, type Hover } from "./map";

const KEY = [["Early", "early"], ["On time", "on"], ["Late, larger means later", "late"], ["No delay reported", "none"]] as const;

export function BusMap({ lines, vehicles, route }: { lines: Line[]; vehicles: Vehicle[]; route: string | null }) {
  const canvas = useRef<HTMLCanvasElement>(null), map = useRef<MapView | null>(null);
  const [area, setArea] = useState<Area>("Dublin"), [hover, setHover] = useState<Hover | null>(null);
  useEffect(() => {
    const view = new MapView(canvas.current!, setHover);
    map.current = view;
    return () => view.destroy();
  }, []);
  useEffect(() => map.current?.setLines(lines), [lines]);
  useEffect(() => { map.current?.setVehicles(vehicles); setHover(null); }, [vehicles]);
  useEffect(() => map.current?.setRoute(route), [route]);
  const box = canvas.current;
  return (
    <>
      <canvas id="map" ref={canvas} role="img" aria-label={`Map drawn by bus routes, with ${vehicles.length} buses. The ranking below has the same routes as text.`} />
      <ul className="key">{KEY.map(([text, kind]) => <li key={kind}><i className={`dot-${kind}`} />{text}</li>)}</ul>
      <div className="places" role="group" aria-label="Area of the map">
        {AREA_NAMES.map((name) => (
          <button key={name} aria-pressed={name === area} onClick={() => { setArea(name); map.current?.go(name); }}>{name}</button>
        ))}
      </div>
      {hover && box && (
        <div id="tip" style={{ left: Math.min(hover.x + 14, box.clientWidth - 230), top: box.offsetTop + Math.max(hover.y - 64, 4) }}>
          {hover.vehicle.route
            ? <><b>{hover.vehicle.route}</b> {hover.vehicle.towards}<br />{hover.vehicle.delay_s === null ? "No delay reported" : sentence(delayText(hover.vehicle.delay_s))}</>
            : "This bus does not report its route"}
        </div>
      )}
    </>
  );
}
