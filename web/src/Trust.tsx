import type { Summary } from "./api";
import { duration } from "./format";

export function Trust({ summary }: { summary: Summary | null }) {
  const slots = new Set(summary?.slots_today.filter((slot) => slot >= 36));
  const text = !summary ? "" : slots.size ? `About ${duration(slots.size * 10)} so far today. The site runs on one computer, so there are gaps when it is off.` : "Nothing recorded yet today.";
  return (
    <section className="below">
      <h2>How far you can trust this</h2>
      <div className="truth">
        <div>
          <h3>What a delay means here</h3>
          <p>The delays are estimates from the National Transport Authority, not measurements made by this site. A stop only counts after the bus has passed it. Buses without tracking are left out instead of being shown as on time.</p>
          <h3>Which buses report delays</h3>
          <p>Dublin Bus, Go-Ahead Ireland and the Waterford city buses. Most other Bus Éireann buses share only their position, so they are on the map but not in the ranking.</p>
        </div>
        <div>
          <h3>How much of today was recorded</h3>
          <p>{text}</p>
          <div className="day" role="img" aria-label={text}>{Array.from({ length: 108 }, (_, i) => <i key={i} className={slots.has(i + 36) ? "yes" : ""} />)}</div>
          <div className="ticks"><span>06:00</span><span>12:00</span><span>18:00</span><span>24:00</span></div>
        </div>
      </div>
    </section>
  );
}
