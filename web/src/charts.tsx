import { useEffect, useRef, useState } from "react";
import type { Hour, Stop } from "./api";
import { delayText, percent, timing } from "./format";

const LEFT = 64, HEIGHT = 230;

export function StopChart({ stops }: { stops: Stop[] }) {
  const box = useRef<HTMLDivElement>(null), [room, setRoom] = useState(900), [picked, setPicked] = useState<Stop | null>(null);
  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => entry && setRoom(entry.contentRect.width));
    observer.observe(box.current!);
    return () => observer.disconnect();
  }, []);
  useEffect(() => setPicked(null), [stops]);
  const known = stops.flatMap((stop) => stop.average_delay_s ?? []);
  const step = Math.min(34, Math.max(13, (room - LEFT - 102) / stops.length)), end = LEFT + stops.length * step;
  const top = Math.max(600, ...known), low = Math.min(-120, ...known);
  const y = (delay: number) => 24 + ((top - delay) / (top - low)) * (HEIGHT - 48), x = (index: number) => LEFT + 12 + index * step;
  const gap = top - low > 1500 ? 600 : 300, ticks: number[] = [];
  for (let tick = Math.ceil(low / gap) * gap; tick <= top; tick += gap) ticks.push(tick);
  const runs: string[][] = [[]];
  stops.forEach((stop, i) => (stop.average_delay_s === null ? runs.push([]) : runs.at(-1)!.push(`${x(i)},${y(stop.average_delay_s)}`)));
  return (
    <>
      <p className="read" aria-live="polite">{picked && picked.average_delay_s !== null
        ? `${picked.name}: ${delayText(picked.average_delay_s)} on average, ${picked.buses} ${picked.buses === 1 ? "bus" : "buses"} recorded` : "\u00a0"}</p>
      <div className="scroll" ref={box}>
        <svg width={end + 86} height={HEIGHT + 34} role="img" aria-label="Average delay at each stop. The table below has the same numbers.">
          <rect className="band" x={LEFT} y={y(300)} width={stops.length * step + 12} height={y(-60) - y(300)} />
          <text x={end + 20} y={(y(300) + y(-60)) / 2 + 5}>On time</text>
          {ticks.map((tick) => <g key={tick}><line className="grid" x1={LEFT} x2={end + 12} y1={y(tick)} y2={y(tick)} /><text x={LEFT - 10} y={y(tick) + 5} textAnchor="end">{tick / 60} min</text></g>)}
          {runs.filter((run) => run.length > 1).map((run) => <polyline key={run[0]} points={run.join(" ")} />)}
          {stops.map((stop, i) => stop.average_delay_s === null
            ? <circle key={i} className="empty" cx={x(i)} cy={y(0)} r="3" />
            : <g key={i} onPointerEnter={() => setPicked(stop)} onClick={() => setPicked(stop)}>
                <rect x={x(i) - step / 2} y="0" width={step} height={HEIGHT} fill="transparent" />
                <circle className={`dot ${timing(stop.average_delay_s)} ${picked === stop ? "picked" : ""}`} cx={x(i)} cy={y(stop.average_delay_s)} r="5" />
              </g>)}
          <text className="strong" x={x(0) - 6} y={HEIGHT + 22}>{stops[0]?.name}</text>
          <text className="strong" x={x(stops.length - 1) + 6} y={HEIGHT + 22} textAnchor="end">{stops.at(-1)?.name}</text>
        </svg>
      </div>
      <details>
        <summary>See the stops as a table</summary>
        <table className="plain"><thead><tr><th>Stop</th><th className="n">Average delay</th><th className="n">Buses</th></tr></thead>
          <tbody>{stops.map((stop, i) => <tr key={i}><td>{stop.name}</td><td className="n">{stop.average_delay_s === null ? "No data" : delayText(stop.average_delay_s)}</td><td className="n">{stop.buses}</td></tr>)}</tbody></table>
      </details>
    </>
  );
}

export function HourChart({ hours }: { hours: Hour[] }) {
  const step = 46, base = 170, tall = 1.45, found = new Map(hours.map((hour) => [hour.hour, hour]));
  const day = Array.from({ length: 24 }, (_, i) => (i + 5) % 24).filter((hour) => (hour >= 6 && hour <= 23) || found.has(hour));
  const text = hours.map((hour) => `${hour.hour}:00, ${percent(hour.late_pct)}`).join("; ");
  return (
    <div className="scroll">
      <svg width={day.length * step + 50} height={base + 30} role="img" aria-label={`Share of late stops by hour. ${text}`}>
        <defs><pattern id="gap" width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><line className="grid wide" y2="7" /></pattern></defs>
        {[0, 50, 100].map((share) => <g key={share}><line className="grid" x1="44" x2={day.length * step + 44} y1={base - share * tall} y2={base - share * tall} /><text x="36" y={base - share * tall + 5} textAnchor="end">{share}%</text></g>)}
        {day.map((hour, i) => {
          const data = found.get(hour), x = 44 + i * step + 11, height = (data?.late_pct ?? 0) * tall, side = Math.max(height - 4, 0);
          return (
            <g key={hour}>
              {data ? <><title>{`${percent(data.late_pct)} late, ${data.stops} stops recorded`}</title>
                {height >= 1 && <path className="late" d={`M${x} ${base}v${-side}q0 ${side - height} 4 ${side - height}h16q4 0 4 ${height - side}v${side}z`} />}
                <text className="strong" x={x + 12} y={base - height - 8} textAnchor="middle">{percent(data.late_pct)}</text></>
                : <rect x={x} y={base - 145} width="24" height="145" fill="url(#gap)" />}
              <text className={data ? "strong" : ""} x={x + 12} y={base + 21} textAnchor="middle">{hour}</text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}
